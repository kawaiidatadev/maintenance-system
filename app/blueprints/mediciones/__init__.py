"""Mediciones: todo lo que se mide en la planta, en un solo lugar.

* Muestreos con límites (inferior, central y superior) de un equipo o una herramienta: se toman N muestras, SAMI
  calcula promedio, desviación, Cp y Cpk, dibuja la gráfica y el histograma y dice si el proceso es capaz.
* Tiempo operativo mensual de los equipos (captura de fin de mes, Excel u OneDrive): de aquí sale la disponibilidad.
* Lecturas de horómetro.
* Unidades de medida (enlace a la configuración).
"""
import io
import re
from datetime import date, datetime, timedelta

from flask import Blueprint, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app import db

mediciones_bp = Blueprint('mediciones', __name__, url_prefix='/mediciones')


def _float(name, form=None):
    raw = (form or request.form).get(name, '')
    raw = str(raw).replace(',', '.').strip()
    if raw == '':
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _int(name, default=None):
    try:
        return int(request.form.get(name) or request.args.get(name) or default)
    except (TypeError, ValueError):
        return default


def _choices():
    from app.blueprints.tools.models import Tool
    from app.models.equipment import Equipment
    from app.services.units import choices
    return {'equipment_list': Equipment.query.order_by(Equipment.code).all(),
            'tool_list': Tool.query.filter(Tool.is_active.isnot(False)).order_by(Tool.code).all(),
            'units': choices(measurement_only=False)}


# ---------------------------------------------------------------------------
# Inicio de Mediciones
# ---------------------------------------------------------------------------
@mediciones_bp.route('/')
@login_required
def index():
    from app.models.equipment_reading import EquipmentReading
    from app.models.measurement import SamplingPlan, SamplingStudy
    from app.services import operating
    plans = SamplingPlan.query.filter_by(is_active=True).all()
    due = [p for p in plans if p.is_due()]
    recent = SamplingStudy.query.order_by(SamplingStudy.taken_at.desc()).limit(6).all()
    year, month = operating.previous_month()
    from app.models.equipment import Equipment
    total_eq = Equipment.query.count()
    captured = len(operating.records(year, month))
    readings = EquipmentReading.query.order_by(EquipmentReading.reading_date.desc()).limit(5).all()
    from app.models.measurement import ProcessVariable
    from app.services.variables import due_variables
    return render_template('mediciones/index.html', plans=plans, due=due, recent=recent, year=year, month=month,
                           captured=captured, total_eq=total_eq, readings=readings, sync=operating.sync_status(),
                           var_count=ProcessVariable.query.filter_by(is_active=True).count(), var_due=len(due_variables()))


# ---------------------------------------------------------------------------
# Muestreos
# ---------------------------------------------------------------------------
@mediciones_bp.route('/muestreos')
@login_required
def sampling():
    from app.models.measurement import SamplingPlan
    show = request.args.get('ver', 'activos')
    query = SamplingPlan.query
    if show != 'todos':
        query = query.filter_by(is_active=True)
    q = (request.args.get('q') or '').strip()
    plans = query.order_by(SamplingPlan.name).all()
    if q:
        ql = q.lower()
        plans = [p for p in plans if ql in (p.name + ' ' + p.characteristic + ' ' + p.subject).lower()]
    return render_template('mediciones/sampling.html', plans=plans, show=show, q=q)


def _plan_from_form(plan):
    errors = []
    plan.name = (request.form.get('name') or '').strip()[:150]
    plan.characteristic = (request.form.get('characteristic') or '').strip()[:120]
    lsl, target, usl = _float('lsl'), _float('target'), _float('usl')
    if not plan.name or not plan.characteristic:
        errors.append('Escribe el nombre del muestreo y qué se mide.')
    if lsl is None or usl is None:
        errors.append('Los límites inferior y superior son obligatorios.')
    else:
        from app.services.sampling import ordered_limits
        lsl, target, usl, swapped = ordered_limits(lsl, target, usl)
        if swapped:
            flash('El límite inferior era mayor que el superior: se acomodaron al revés.', 'warning')
        if lsl == usl:
            errors.append('Los límites inferior y superior no pueden ser iguales.')
        if target is not None and not (lsl <= target <= usl):
            errors.append('El límite central debe quedar entre el inferior y el superior.')
    plan.lsl, plan.target, plan.usl = lsl, target, usl
    plan.unit_id = _int('unit_id') or None
    plan.sample_size = max(2, min(500, _int('sample_size', 20)))
    plan.decimals = max(0, min(6, _int('decimals', 3)))
    plan.equipment_id = _int('equipment_id') or None
    plan.tool_id = _int('tool_id') or None
    plan.reference_label = (request.form.get('reference_label') or '').strip()[:60] or None
    plan.frequency_days = _int('frequency_days') or None
    plan.instructions = (request.form.get('instructions') or '').strip() or None
    if not plan.equipment_id and not plan.tool_id:
        errors.append('Liga el muestreo a un equipo, a una herramienta o a ambos.')
    return errors


@mediciones_bp.route('/muestreos/nuevo', methods=['GET', 'POST'])
@login_required
def plan_create():
    from app.models.measurement import SamplingPlan
    plan = SamplingPlan(sample_size=20, decimals=3, equipment_id=request.args.get('equipment_id', type=int),
                        tool_id=request.args.get('tool_id', type=int))
    if request.method == 'POST':
        errors = _plan_from_form(plan)
        if not errors:
            plan.created_by_id = current_user.id
            db.session.add(plan)
            db.session.commit()
            flash(f'Muestreo «{plan.name}» creado. Ya puedes tomar la primera muestra.', 'success')
            return redirect(url_for('mediciones.plan_view', plan_id=plan.id))
        for e in errors:
            flash(e, 'danger')
    return render_template('mediciones/plan_form.html', plan=plan, **_choices())


@mediciones_bp.route('/muestreos/<int:plan_id>/editar', methods=['GET', 'POST'])
@login_required
def plan_edit(plan_id):
    from app.models.measurement import SamplingPlan
    plan = SamplingPlan.query.get_or_404(plan_id)
    if request.method == 'POST':
        errors = _plan_from_form(plan)
        if not errors:
            db.session.commit()
            flash('Muestreo actualizado. Las tomas anteriores conservan los límites con que se hicieron.', 'success')
            return redirect(url_for('mediciones.plan_view', plan_id=plan.id))
        db.session.rollback()
        for e in errors:
            flash(e, 'danger')
    return render_template('mediciones/plan_form.html', plan=plan, **_choices())


@mediciones_bp.route('/muestreos/<int:plan_id>/archivar', methods=['POST'])
@login_required
def plan_archive(plan_id):
    from app.models.measurement import SamplingPlan
    plan = SamplingPlan.query.get_or_404(plan_id)
    plan.is_active = not plan.is_active
    db.session.commit()
    flash('Muestreo reactivado.' if plan.is_active else 'Muestreo archivado: su historial se conserva.', 'info')
    return redirect(url_for('mediciones.plan_view', plan_id=plan.id))


@mediciones_bp.route('/muestreos/<int:plan_id>')
@login_required
def plan_view(plan_id):
    from app.models.measurement import SamplingPlan
    from app.services import sampling as svc
    plan = SamplingPlan.query.get_or_404(plan_id)
    studies = plan.studies.all()
    return render_template('mediciones/plan_view.html', plan=plan, studies=studies, trend=svc.cpk_trend(studies))


@mediciones_bp.route('/muestreos/<int:plan_id>/tomar', methods=['GET', 'POST'])
@login_required
def study_new(plan_id):
    from app.models.measurement import SamplingPlan, SamplingStudy
    from app.services import sampling as svc
    plan = SamplingPlan.query.get_or_404(plan_id)
    if request.method == 'POST':
        values, notes, source = [], [], 'manual'
        upload = request.files.get('archivo')
        if upload and upload.filename:
            try:
                values, limits, notes = svc.parse_workbook(io.BytesIO(upload.read()))
                source = 'excel'
                if limits and (limits.get('lsl'), limits.get('usl')) != (None, None):
                    lo, _, hi, _ = svc.ordered_limits(limits.get('lsl'), limits.get('target'), limits.get('usl'))
                    if lo is not None and hi is not None and (abs(lo - plan.lsl) > 1e-9 or abs(hi - plan.usl) > 1e-9):
                        notes.append(f'El archivo traía límites {lo:g} – {hi:g}; se usaron los del muestreo ({plan.lsl:g} – {plan.usl:g}).')
            except Exception as exc:   # noqa: BLE001 - archivo dañado o de otro formato
                flash(f'No se pudo leer el Excel: {exc}', 'danger')
                return redirect(request.url)
        else:
            values = [v for v in (_float(f'v{i}') for i in range(1, 501)) if v is not None]
            pasted = svc.parse_values(request.form.get('pegado', ''))
            if pasted and not values:
                values = pasted
        if len(values) < 2:
            flash('Captura al menos 2 valores (o pega la columna desde Excel).', 'danger')
            return render_template('mediciones/study_new.html', plan=plan, values=values)
        if len(values) != plan.sample_size:
            notes.append(f'Se capturaron {len(values)} valores; el muestreo pide {plan.sample_size}.')
        st = svc.stats(values, plan.lsl, plan.target, plan.usl)
        taken = request.form.get('taken_at')
        try:
            from app.utils import parse_local_datetime
            taken_at = parse_local_datetime(taken) if taken else datetime.utcnow()
        except Exception:   # noqa: BLE001
            taken_at = datetime.utcnow()
        taken_at = taken_at or datetime.utcnow()
        study = SamplingStudy(plan_id=plan.id, taken_at=taken_at, taken_by_id=current_user.id,
                              reference=(request.form.get('reference') or '').strip()[:120] or None,
                              equipment_id=plan.equipment_id, tool_id=plan.tool_id, lsl=plan.lsl, target=plan.target,
                              usl=plan.usl, values=values, n=st['n'], mean=st['mean'], std=st['std'], min_value=st['min'],
                              max_value=st['max'], cp=st['cp'], cpk=st['cpk'], ppm=st['ppm'], out_of_spec=st['out_of_spec'],
                              result=st['result'], source=source,
                              notes='\n'.join(filter(None, [(request.form.get('notes') or '').strip()] + notes)) or None)
        db.session.add(study)
        db.session.commit()
        label = study.result_info[0]
        flash(f'Muestra guardada: {label}' + (f' (Cpk {st["cpk"]:.2f})' if st['cpk'] is not None else '') + '.',
              study.result_info[1] if study.result_info[1] != 'secondary' else 'info')
        return redirect(url_for('mediciones.study_view', study_id=study.id))
    return render_template('mediciones/study_new.html', plan=plan, values=[])


@mediciones_bp.route('/muestreos/estudio/<int:study_id>')
@login_required
def study_view(study_id):
    from app.models.measurement import RESULTS, SamplingStudy
    from app.services import sampling as svc
    study = SamplingStudy.query.get_or_404(study_id)
    d = study.plan.decimals
    st = svc.stats(study.values, study.lsl, study.target, study.usl)
    return render_template('mediciones/study_view.html', study=study, plan=study.plan, st=st, results=RESULTS,
                           run=svc.run_chart(study.values, study.lsl, study.target, study.usl, d),
                           hist=svc.histogram(study.values, study.lsl, study.target, study.usl, d))


@mediciones_bp.route('/muestreos/estudio/<int:study_id>/orden', methods=['POST'])
@login_required
def study_create_order(study_id):
    """Crea una OT correctiva para revisar el equipo/herramienta de un muestreo fuera de límites."""
    from app.models.measurement import SamplingStudy
    from app.models.work_order import WorkOrder
    study = SamplingStudy.query.get_or_404(study_id)
    if study.work_order_id:
        return redirect(url_for('work_orders.view_order', id=study.work_order_id))
    plan = study.plan
    from app.utils.work_order_utils import generate_work_order_number
    number = generate_work_order_number()
    cpk = f'Cpk {study.cpk:.2f}' if study.cpk is not None else 'sin Cpk'
    order = WorkOrder(number=number, equipment_id=study.equipment_id, created_by_id=current_user.id,
                      problem_description=(f'Muestreo «{plan.name}» {study.result_info[0].lower()} ({cpk}, '
                                           f'{study.out_of_spec} de {study.n} muestras fuera de {study.lsl:g}–{study.usl:g} '
                                           f'{plan.unit_code}).' + (f' Herramienta: {plan.tool.code} {plan.tool.name}.' if plan.tool else '')
                                           + ' Revisar y ajustar; después tomar un muestreo nuevo.'),
                      work_type='corrective', status='open', priority_level='P2')
    db.session.add(order)
    db.session.flush()
    study.work_order_id = order.id
    db.session.commit()
    flash(f'Se creó la OT {order.number} para corregir el proceso.', 'success')
    return redirect(url_for('work_orders.view_order', id=order.id))


@mediciones_bp.route('/muestreos/estudio/<int:study_id>/excel')
@login_required
def study_export(study_id):
    import openpyxl
    from openpyxl.styles import Font
    from app.models.measurement import SamplingStudy
    study = SamplingStudy.query.get_or_404(study_id)
    plan = study.plan
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Muestreo'
    rows = [('Muestreo', plan.name), ('Característica', plan.characteristic), ('Unidad', plan.unit_code),
            ('Equipo', f'{study.equipment.code} {study.equipment.name}' if study.equipment else ''),
            ('Herramienta', f'{study.tool.code} {study.tool.name}' if study.tool else ''),
            (plan.reference_label or 'Referencia', study.reference or ''), ('Fecha', study.taken_at.strftime('%d/%m/%Y %H:%M')),
            ('LEI', study.lsl), ('LC', study.target), ('LES', study.usl), ('n', study.n), ('Promedio', study.mean),
            ('Desviación estándar', study.std), ('Cp', study.cp), ('Cpk', study.cpk), ('PPM esperadas', study.ppm),
            ('Fuera de límites', study.out_of_spec), ('Resultado', study.result_info[0])]
    for r in rows:
        ws.append(list(r))
    for row in ws.iter_rows(min_row=1, max_row=len(rows), max_col=1):
        row[0].font = Font(bold=True)
    ws.append([])
    ws.append(['Muestra', plan.characteristic, 'LEI', 'LC', 'LES'])
    for i, v in enumerate(study.values, start=1):
        ws.append([i, v, study.lsl, study.target, study.usl])
    ws.column_dimensions['A'].width = 22
    ws.column_dimensions['B'].width = 34
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f'muestreo_{study.id}.xlsx',
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


# ---------------------------------------------------------------------------
# Tiempo operativo mensual
# ---------------------------------------------------------------------------
def _period_args():
    from app.services import operating
    py, pm = operating.previous_month()
    raw = request.values.get('periodo') or ''
    try:
        year, month = (int(x) for x in raw.split('-')[:2])
        if not (1 <= month <= 12):
            raise ValueError
    except ValueError:
        year, month = py, pm
    return year, month


@mediciones_bp.route('/tiempo-operativo', methods=['GET', 'POST'])
@login_required
def operating():
    from app.models.equipment import Equipment
    from app.services import operating as svc
    year, month = _period_args()
    if request.method == 'POST':
        saved = 0
        for eq_id in request.form.getlist('eq'):
            try:
                eq_id = int(eq_id)
            except ValueError:
                continue
            data = {f: _float(f'{f}_{eq_id}') for f in ('scheduled_hours', 'operating_hours', 'planned_stop_hours',
                                                         'unplanned_stop_hours', 'counter_start', 'counter_end')}
            note = (request.form.get(f'notes_{eq_id}') or '').strip() or None
            if all(v is None for v in data.values()) and not note:
                continue
            if any(v is not None and v < 0 for v in data.values()):
                flash(f'Equipo {eq_id}: no se aceptan horas negativas.', 'danger')
                continue
            data['notes'] = note
            svc.save(eq_id, year, month, data, request.form.get(f'source_{eq_id}') or 'manual', current_user.id)
            saved += 1
        db.session.commit()
        flash(f'Tiempo operativo de {month:02d}/{year} guardado para {saved} equipo(s).', 'success')
        return redirect(url_for('mediciones.operating', periodo=f'{year:04d}-{month:02d}', area=request.form.get('area') or None))
    status = svc.sync_status()
    if status.get('pending'):
        try:
            res = svc.sync_now(current_user.id)
            if res and res[0]:
                flash(f'Se leyó el archivo sincronizado: {res[0]} registro(s) actualizados.', 'info')
        except Exception as exc:   # noqa: BLE001
            flash(f'No se pudo leer el archivo sincronizado: {exc}', 'warning')
        status = svc.sync_status()
    equipment = Equipment.query.order_by(Equipment.code).all()
    crit = request.args.get('criticidad')
    if crit:
        equipment = [e for e in equipment if (e.criticality or '') == crit]
    current = svc.records(year, month)
    rows = []
    for eq in equipment:
        rec = current.get(eq.id)
        rows.append({'eq': eq, 'rec': rec, 'sug': svc.suggestion(eq, year, month)})
    done = sum(1 for r in rows if r['rec'])
    avail = [r['rec'].availability for r in rows if r['rec'] and r['rec'].availability is not None]
    return render_template('mediciones/operating.html', rows=rows, year=year, month=month, done=done, crit=crit,
                           period=f'{year:04d}-{month:02d}', sync=status,
                           avg=round(sum(avail) / len(avail), 1) if avail else None)


@mediciones_bp.route('/tiempo-operativo/plantilla')
@login_required
def operating_template_download():
    from app.models.equipment import Equipment
    from app.services import operating as svc
    year, month = _period_args()
    buf = svc.template_workbook(year, month, Equipment.query.order_by(Equipment.code).all())
    return send_file(buf, as_attachment=True, download_name=f'tiempo_operativo_{year:04d}-{month:02d}.xlsx',
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


@mediciones_bp.route('/tiempo-operativo/importar', methods=['POST'])
@login_required
def operating_import():
    from app.services import operating as svc
    year, month = _period_args()
    upload = request.files.get('archivo')
    if not upload or not upload.filename:
        flash('Elige el archivo de Excel.', 'danger')
        return redirect(url_for('mediciones.operating', periodo=f'{year:04d}-{month:02d}'))
    try:
        rows = svc.parse_workbook(io.BytesIO(upload.read()))
        saved, notes = svc.import_rows(rows, 'excel', default_period=(year, month), user_id=current_user.id)
    except Exception as exc:   # noqa: BLE001
        flash(f'No se pudo leer el Excel: {exc}', 'danger')
        return redirect(url_for('mediciones.operating', periodo=f'{year:04d}-{month:02d}'))
    flash(f'Se importaron {saved} registro(s) de tiempo operativo.', 'success' if saved else 'warning')
    for n in notes[:8]:
        flash(n, 'warning')
    if len(notes) > 8:
        flash(f'… y {len(notes) - 8} aviso(s) más.', 'warning')
    return redirect(url_for('mediciones.operating', periodo=f'{year:04d}-{month:02d}'))


@mediciones_bp.route('/tiempo-operativo/sincronizar', methods=['POST'])
@login_required
def operating_sync():
    from app.models.setting import Setting
    from app.services import operating as svc
    year, month = _period_args()
    if 'sync_path' in request.form:
        if not current_user.can('measurements', 'configurar'):
            flash('Sólo quien configura Mediciones puede cambiar la ruta del archivo.', 'danger')
            return redirect(url_for('mediciones.operating', periodo=f'{year:04d}-{month:02d}'))
        Setting.set('operating.sync_path', (request.form.get('sync_path') or '').strip().strip('"'))
        Setting.set('operating.sync_mtime', '')
        flash('Ruta del archivo guardada.', 'success')
    try:
        res = svc.sync_now(current_user.id, force=True)
        if res is None:
            flash('No hay archivo configurado.', 'info')
        else:
            flash(f'Archivo leído: {res[0]} registro(s) actualizados.', 'success')
            for n in res[1][:8]:
                flash(n, 'warning')
    except Exception as exc:   # noqa: BLE001
        flash(str(exc), 'danger')
    return redirect(url_for('mediciones.operating', periodo=f'{year:04d}-{month:02d}'))


@mediciones_bp.route('/tiempo-operativo/equipo/<int:equipment_id>')
@login_required
def operating_equipment(equipment_id):
    from app.models.equipment import Equipment
    from app.models.measurement import OperatingMonth
    eq = Equipment.query.get_or_404(equipment_id)
    months = OperatingMonth.query.filter_by(equipment_id=eq.id).order_by(OperatingMonth.year.desc(), OperatingMonth.month.desc()).limit(24).all()
    return render_template('mediciones/operating_equipment.html', eq=eq, months=months)


# ---------------------------------------------------------------------------
# Lecturas de horómetro
# ---------------------------------------------------------------------------
@mediciones_bp.route('/lecturas', methods=['GET', 'POST'])
@login_required
def readings():
    from app.models.equipment import Equipment
    from app.models.equipment_reading import EquipmentReading
    if request.method == 'POST':
        eq = Equipment.query.get(_int('equipment_id') or 0)
        value = _float('reading_value')
        if not eq or value is None:
            flash('Elige el equipo y escribe la lectura.', 'danger')
            return redirect(url_for('mediciones.readings'))
        prev = eq.last_counter_value
        if prev is not None and value < prev and not request.form.get('counter_replaced'):
            flash(f'La lectura ({value:g} h) es menor que la anterior ({prev:g} h). Si se cambió el horómetro, márcalo.', 'danger')
            return redirect(url_for('mediciones.readings'))
        notes = (request.form.get('notes') or '').strip() or None
        if request.form.get('counter_replaced') and prev is not None:
            notes = ((notes or '') + f' [Cambio de horómetro; lectura anterior {prev:g} h]').strip()
        db.session.add(EquipmentReading(equipment_id=eq.id, reading_value=value, operator_id=current_user.id, notes=notes))
        eq.last_counter_value = value
        eq.last_counter_reading_date = date.today()
        if not eq.operating_time_method:
            eq.operating_time_method = 'counter_reading'
            if eq.initial_counter_value is None:
                eq.initial_counter_value = value
        eq.update_operating_hours()
        db.session.commit()
        flash(f'Lectura de {value:g} h registrada para {eq.code}.', 'success')
        return redirect(url_for('mediciones.readings'))
    recent = EquipmentReading.query.order_by(EquipmentReading.reading_date.desc()).limit(80).all()
    return render_template('mediciones/readings.html', recent=recent,
                           equipment_list=Equipment.query.order_by(Equipment.code).all())


# ---------------------------------------------------------------------------
# Variables de proceso (rondas de medición y verificaciones contra referencia)
# ---------------------------------------------------------------------------
def _variable_from_form(v):
    errors = []
    v.name = (request.form.get('name') or '').strip()[:120]
    v.equipment_id = _int('equipment_id') or v.equipment_id
    v.group_name = (request.form.get('group_name') or '').strip()[:80] or None
    v.unit_id = _int('unit_id') or None
    v.min_value, v.target, v.max_value = _float('min_value'), _float('target'), _float('max_value')
    v.decimals = max(0, min(6, _int('decimals', 1)))
    v.frequency_days = _int('frequency_days') or None
    v.mode = request.form.get('mode') if request.form.get('mode') in ('ronda', 'verificacion') else 'ronda'
    v.reference_tool_id = (_int('reference_tool_id') or None) if v.mode == 'verificacion' else None
    v.context_label = (request.form.get('context_label') or '').strip()[:60] or None
    if not v.name or not v.equipment_id:
        errors.append('Escribe el nombre de la variable y elige el equipo.')
    if v.min_value is not None and v.max_value is not None and v.min_value > v.max_value:
        v.min_value, v.max_value = v.max_value, v.min_value
        flash('El mínimo era mayor que el máximo: se acomodaron al revés.', 'warning')
    return errors


@mediciones_bp.route('/variables')
@login_required
def variables():
    from app.models.measurement import ProcessVariable
    from app.services import variables as svc
    rows = ProcessVariable.query.filter_by(is_active=True).order_by(ProcessVariable.equipment_id, ProcessVariable.sort_order, ProcessVariable.id).all()
    by_eq = {}
    for v in rows:
        by_eq.setdefault(v.equipment, []).append(v)
    q = (request.args.get('q') or '').strip().lower()
    if q:
        by_eq = {e: vs for e, vs in by_eq.items() if q in (f'{e.code} {e.name} '.lower() + ' '.join(v.name.lower() for v in vs))}
    return render_template('mediciones/variables.html', by_eq=by_eq, q=q, svc=svc, due=svc.due_variables(),
                           alerts=svc.recent_out_of_range(), presets=svc.PRESETS)


@mediciones_bp.route('/variables/nueva', methods=['GET', 'POST'])
@login_required
def variable_create():
    from app.models.equipment import Equipment
    from app.models.measurement import MODES, ProcessVariable
    from app.services import variables as svc
    v = ProcessVariable(equipment_id=request.args.get('equipment_id', type=int), decimals=1,
                        mode=request.args.get('modo') if request.args.get('modo') in ('ronda', 'verificacion') else 'ronda')
    if request.method == 'POST':
        preset = request.form.get('preset')
        if preset in svc.PRESETS:
            eq = Equipment.query.get(_int('equipment_id') or 0)
            if not eq:
                flash('Elige el equipo.', 'danger')
            else:
                made = svc.create_from_preset(eq, preset, current_user.id, zones=_int('zones', 0))
                flash(f'Se crearon {made} variable(s) de «{svc.PRESETS[preset][0]}» en {eq.code}. Ajusta los límites que falten.', 'success')
                return redirect(url_for('mediciones.variables_equipment', equipment_id=eq.id))
        else:
            errors = _variable_from_form(v)
            if not errors:
                v.created_by_id = current_user.id
                db.session.add(v)
                db.session.commit()
                flash(f'Variable «{v.name}» creada.', 'success')
                return redirect(url_for('mediciones.variables_equipment', equipment_id=v.equipment_id))
            for e in errors:
                flash(e, 'danger')
    return render_template('mediciones/variable_form.html', v=v, modes=MODES, presets=svc.PRESETS, **_choices())


@mediciones_bp.route('/variables/<int:variable_id>/editar', methods=['GET', 'POST'])
@login_required
def variable_edit(variable_id):
    from app.models.measurement import MODES, ProcessVariable
    from app.services import variables as svc
    v = ProcessVariable.query.get_or_404(variable_id)
    if request.method == 'POST':
        errors = _variable_from_form(v)
        if not errors:
            db.session.commit()
            flash('Variable actualizada.', 'success')
            return redirect(url_for('mediciones.variable_view', variable_id=v.id))
        db.session.rollback()
        for e in errors:
            flash(e, 'danger')
    return render_template('mediciones/variable_form.html', v=v, modes=MODES, presets=svc.PRESETS, **_choices())


@mediciones_bp.route('/variables/<int:variable_id>/archivar', methods=['POST'])
@login_required
def variable_archive(variable_id):
    from app.models.measurement import ProcessVariable
    v = ProcessVariable.query.get_or_404(variable_id)
    v.is_active = not v.is_active
    db.session.commit()
    flash('Variable reactivada.' if v.is_active else 'Variable archivada: sus lecturas se conservan.', 'info')
    return redirect(url_for('mediciones.variables_equipment', equipment_id=v.equipment_id))


def _period_since():
    days = request.args.get('dias', type=int) or 90
    return days, datetime.utcnow() - timedelta(days=days)


@mediciones_bp.route('/variables/equipo/<int:equipment_id>')
@login_required
def variables_equipment(equipment_id):
    from app.models.equipment import Equipment
    from app.models.measurement import ProcessVariable, VariableReading
    from app.services import variables as svc
    eq = Equipment.query.get_or_404(equipment_id)
    days, since = _period_since()
    rows = ProcessVariable.query.filter_by(equipment_id=eq.id).order_by(ProcessVariable.is_active.desc(), ProcessVariable.sort_order, ProcessVariable.id).all()
    cards = []
    for v in rows:
        if v.is_verification:
            rl = svc.runs(v, limit=20)
            cards.append({'v': v, 'runs': rl, 'chart': svc.runs_history_chart(rl, v)})
        else:
            rs = VariableReading.query.filter(VariableReading.variable_id == v.id, VariableReading.taken_at >= since).order_by(VariableReading.taken_at).all()
            cards.append({'v': v, 'readings': rs, 'stats': svc.stats(rs, v), 'chart': svc.control_chart(rs, v), 'last': v.last_reading()})
    return render_template('mediciones/variables_equipment.html', eq=eq, cards=cards, days=days,
                           has_round=any(not c['v'].is_verification and c['v'].is_active for c in cards))


@mediciones_bp.route('/variables/equipo/<int:equipment_id>/registrar', methods=['GET', 'POST'])
@login_required
def variables_record_new(equipment_id):
    """Ronda de medición: todas las variables del equipo en una sola captura (vacío = no se midió)."""
    from app.models.equipment import Equipment
    from app.models.measurement import ProcessVariable
    from app.services import variables as svc
    eq = Equipment.query.get_or_404(equipment_id)
    vars_ = ProcessVariable.query.filter_by(equipment_id=eq.id, is_active=True, mode='ronda') \
        .order_by(ProcessVariable.group_name, ProcessVariable.sort_order, ProcessVariable.id).all()
    if request.method == 'POST':
        values = {v.id: _float(f'val_{v.id}') for v in vars_}
        if all(x is None for x in values.values()):
            flash('Escribe al menos una lectura.', 'danger')
            return redirect(request.url)
        from app.utils import parse_local_datetime
        taken = parse_local_datetime(request.form.get('taken_at')) if request.form.get('taken_at') else None
        saved, bad = svc.record_round(vars_, values, current_user.id, taken, (request.form.get('notes') or '').strip()[:300] or None)
        order = None
        if bad and request.form.get('crear_ot') and current_user.can('work_orders', 'crear'):
            from app.models.work_order import WorkOrder
            text = '; '.join(f'{v.name} = {val:g} {v.unit_code} (rango {v.range_label})' for v, val in bad)
            from app.utils.work_order_utils import generate_work_order_number
            order = WorkOrder(number=generate_work_order_number(), equipment_id=eq.id, created_by_id=current_user.id,
                              work_type='corrective', status='open', priority_level='P2',
                              problem_description=f'Variables fuera de rango en la ronda de medición: {text}.')
            db.session.add(order)
            db.session.flush()
            for r in saved:
                if r.out_of_range:
                    r.work_order_id = order.id
        db.session.commit()
        if bad:
            flash(f'Ronda guardada ({len(saved)} lecturas). Fuera de rango: ' + ', '.join(f'{v.name} {val:g}' for v, val in bad)
                  + (f'. Se creó la OT {order.number}.' if order else '.'), 'warning')
        else:
            flash(f'Ronda guardada: {len(saved)} lecturas, todas dentro de rango.', 'success')
        return redirect(url_for('mediciones.variables_equipment', equipment_id=eq.id))
    groups = {}
    for v in vars_:
        groups.setdefault(v.group_name or 'General', []).append(v)
    return render_template('mediciones/variables_record.html', eq=eq, groups=groups, svc=svc)


@mediciones_bp.route('/variables/<int:variable_id>')
@login_required
def variable_view(variable_id):
    from app.models.measurement import ProcessVariable, VariableReading
    from app.services import variables as svc
    v = ProcessVariable.query.get_or_404(variable_id)
    days, since = _period_since()
    if v.is_verification:
        rl = svc.runs(v)
        sel = request.args.get('corrida')
        run = next((g for g in rl if g['batch'] == sel), rl[0] if rl else None)
        return render_template('mediciones/variable_view.html', v=v, runs=rl, run=run, days=days,
                               history=svc.runs_history_chart(rl, v), run_svg=svc.run_chart(run, v) if run else '')
    rs = VariableReading.query.filter(VariableReading.variable_id == v.id, VariableReading.taken_at >= since).order_by(VariableReading.taken_at).all()
    return render_template('mediciones/variable_view.html', v=v, readings=rs, stats=svc.stats(rs, v), chart=svc.control_chart(rs, v), days=days)


@mediciones_bp.route('/variables/<int:variable_id>/corrida', methods=['GET', 'POST'])
@login_required
def variable_run_new(variable_id):
    """Verificación: una corrida con la lectura del equipo y la de referencia en cada momento."""
    from app.models.measurement import ProcessVariable
    from app.services import variables as svc
    v = ProcessVariable.query.get_or_404(variable_id)
    if request.method == 'POST':
        rows = []
        for i in range(1, 121):
            eqv, ref = _float(f'eq_{i}'), _float(f'ref_{i}')
            if eqv is None or ref is None:
                continue
            rows.append((_int(f't_{i}', (i - 1) * 60), eqv, ref))
        pasted = request.form.get('pegado') or ''
        if not rows and pasted.strip():
            for n, line in enumerate(pasted.strip().splitlines()):
                nums = [svc._num(x) for x in re.split(r'[\t;\s]+', line.strip()) if x.strip()]
                nums = [x for x in nums if x is not None]
                if len(nums) >= 3:
                    rows.append((int(nums[0]), nums[1], nums[2]))
                elif len(nums) == 2:
                    rows.append((n * 60, nums[0], nums[1]))
        if len(rows) < 2:
            flash('Captura al menos dos lecturas (equipo y referencia).', 'danger')
            return redirect(request.url)
        from app.utils import parse_local_datetime
        started = parse_local_datetime(request.form.get('taken_at')) if request.form.get('taken_at') else None
        context = (request.form.get('context') or '').strip()[:80] or None
        saved, bad = svc.record_run(v, context, rows, current_user.id, started, (request.form.get('notes') or '').strip()[:300] or None)
        db.session.commit()
        worst = max(abs(r.difference) for r in saved)
        flash(f'Corrida guardada: {len(saved)} lecturas, diferencia máxima {worst:.1f} {v.unit_code}.'
              + (f' {len(bad)} fuera de tolerancia.' if bad else ' Todo dentro de tolerancia.'), 'warning' if bad else 'success')
        return redirect(url_for('mediciones.variable_view', variable_id=v.id, corrida=saved[0].batch))
    return render_template('mediciones/variable_run.html', v=v)


@mediciones_bp.route('/variables/importar', methods=['POST'])
@login_required
def variables_import():
    from app.models.equipment import Equipment
    from app.models.measurement import ProcessVariable
    from app.services import variables as svc
    upload = request.files.get('archivo')
    back = request.form.get('volver') or url_for('mediciones.variables')
    if not back.startswith('/'):
        back = url_for('mediciones.variables')
    if not upload or not upload.filename:
        flash('Elige el archivo de Excel.', 'danger')
        return redirect(back)
    data = io.BytesIO(upload.read())
    try:
        var = ProcessVariable.query.get(_int('variable_id') or 0)
        if var is not None and var.is_verification:
            runs_in, limits = svc.parse_verification_workbook(data)
            if limits and var.min_value is None and var.max_value is None:
                var.min_value, var.max_value = limits.get('min'), limits.get('max')
            saved, skipped = svc.import_runs(var, runs_in, current_user.id)
            flash(f'Se importaron {len(runs_in) - skipped} corrida(s) con {saved} lecturas' + (f'; {skipped} ya existían.' if skipped else '.'), 'success')
        else:
            eq = Equipment.query.get(_int('equipment_id') or 0)
            rows, _ = svc.parse_round_workbook(data)
            saved, created, notes = svc.import_rounds(rows, None, equipment=eq, user_id=current_user.id,
                                                      create_missing=bool(request.form.get('crear_variables')))
            flash(f'Se importaron {saved} lecturas de {len(rows)} ronda(s)'
                  + (f'; se crearon {created} variable(s) nuevas (pon sus límites).' if created else '.'), 'success' if saved else 'warning')
            for n in notes[:6]:
                flash(n, 'warning')
    except Exception as exc:   # noqa: BLE001
        db.session.rollback()
        flash(f'No se pudo leer el Excel: {exc}', 'danger')
    return redirect(back)
