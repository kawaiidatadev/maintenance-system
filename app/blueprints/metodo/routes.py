from datetime import datetime

from flask import abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.blueprints.metodo import metodo_bp, services as S, trees as T
from app.blueprints.metodo.models import (CAUSE_CATEGORIES, MECHANISMS, WINDOW_STATUSES, DecisionRecord,
                                          DiagnosticEntry, FailureAnalysis, MaintenanceWindow)


def _audit(action, details=''):
    try:
        from app.core.access import audit
        audit('metodo', action, details)
    except Exception:
        pass


def _parse_dt(value):
    if not value:
        return None
    for fmt in ('%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


@metodo_bp.route('/')
@login_required
def index():
    return render_template('metodo/index.html', stages=S.stage_status(), trees=T.TREES)


@metodo_bp.route('/diagramas')
@login_required
def trees():
    recent = DecisionRecord.query.order_by(DecisionRecord.created_at.desc()).limit(15).all()
    return render_template('metodo/trees.html', trees=T.TREES, recent=recent, tree_by_key=T.TREE_BY_KEY,
                           record_labels=S.RECORD_LABELS)


@metodo_bp.route('/diagrama/<key>')
@login_required
def diagram(key):
    tree = T.TREE_BY_KEY.get(key)
    if not tree:
        abort(404)
    record_type = request.args.get('tipo') or ''
    allowed = [t for t in (tree.get('applies_to') or '').split('|') if t and t != 'none']
    if not record_type and allowed:
        record_type = allowed[0]
    record = S.get_record(record_type, request.args.get('id', type=int)) if record_type in allowed else None
    state = map_state(tree, record) if tree.get('map') else None
    records = [(r.id, S.record_title(record_type, r)) for r in S.recent_records(record_type)] if allowed else []
    previous = S.last_decision(key, record_type, record.id) if record is not None else None
    return render_template('metodo/diagram.html', tree=tree, tree_json=T.public(tree), record=record,
                           record_type=record_type, allowed=allowed, records=records,
                           record_title=S.record_title(record_type, record), record_url=S.record_url(record_type, record) if record else '',
                           record_labels=S.RECORD_LABELS, suggestions=S.suggestions(tree, record_type, record),
                           previous=previous, state=state, levels=S.LEVELS)


@metodo_bp.route('/diagrama/<key>/aplicar', methods=['POST'])
@login_required
def apply_decision(key):
    tree = T.TREE_BY_KEY.get(key)
    if not tree or tree.get('map'):
        abort(404)
    payload = request.get_json(silent=True) or {}
    record_type = payload.get('record_type') or ''
    record = S.get_record(record_type, payload.get('record_id')) if T.applies(tree, record_type) else None
    answers = {str(k): str(v) for k, v in (payload.get('answers') or {}).items()}
    try:
        decision, message, url = S.apply_decision(tree, record_type, record, answers, current_user)
    except ValueError as exc:
        return jsonify({'ok': False, 'message': str(exc)}), 400
    _audit(f'Diagrama: {tree["short"]}', f'{S.record_title(record_type, record) or "consulta"} → {decision.outcome}')
    return jsonify({'ok': True, 'message': message,
                    'redirect': url or (S.record_url(record_type, record) if record is not None else None)})


# ---------------------------------------------------------------------------
# Estado en vivo del mapa de flujo de una OT
# ---------------------------------------------------------------------------
def map_state(tree, order):
    """Estado de cada nodo del mapa para una OT: done | current | skip | todo."""
    if order is None or tree['key'] != 'flujo_ot':
        return None
    from app.blueprints.incidents.models import Incident
    level = order.priority_level
    done = {'aviso'}
    decisions = {}
    if level:
        done.add('prio')
    decisions['q_inm'] = 'yes' if level == 'P0' else 'no' if level else None
    decisions['q_pers'] = 'yes' if level == 'P0' else None
    decisions['q_estado'] = 'yes' if level in ('SEG', 'ESP') else 'no' if level else None
    decisions['q_parada'] = 'yes' if level == 'P4' or order.pending_reason == 'parada' else 'no' if level else None
    if order.maintenance_window_id:
        done.add('ventana')
    if order.assigned_to_id:
        done.add('plan')
    try:
        from app.blueprints.external_services.models import ExternalService
        has_ext = ExternalService.query.filter_by(work_order_id=order.id).first() is not None
    except Exception:
        has_ext = False
    decisions['q_ext'] = 'yes' if has_ext else ('no' if order.assigned_to_id else None)
    if has_ext:
        done.add('externo')
    try:
        from app.blueprints.processes.flows import _wo_lockouts, _wo_procedures
        procs, locks = _wo_procedures(order), _wo_lockouts(order)
    except Exception:
        procs, locks = [], []
    if order.start_date or locks:
        done.add('prep')
    decisions['q_rep'] = 'no' if order.pending_reason == 'repuesto' else ('yes' if order.start_date else None)
    if order.pending_reason == 'repuesto' and order.start_date:
        done.add('esp_rep')
    if locks or (order.start_date and not procs):
        done.add('permiso')
    if order.start_date:
        done.add('ejec')
    if order.completion_date:
        done.add('pruebas')
    state = order.completion_state
    decisions['q_final'] = 'no' if state in ('provisional', 'pendiente') else ('yes' if order.completion_date else None)
    if order.status == 'closed':
        done.add('cierre')
    analysis = FailureAnalysis.query.filter_by(work_order_id=order.id).first()
    if analysis is not None:
        decisions['q_anal'] = 'yes'
        if analysis.status == 'closed':
            done.add('analisis')
    elif order.status == 'closed':
        decisions['q_anal'] = 'yes' if S.analysis_suggested(order) else 'no'
    analysis_done = analysis.status == 'closed' if analysis is not None else decisions.get('q_anal') == 'no'
    if order.status == 'closed' and analysis_done:
        done.add('fin')
    # Recorrido efectivo: seguir las decisiones conocidas
    path, node_id, current = [], tree['start'], None
    for _ in range(60):
        node = tree['by_id'].get(node_id)
        if node is None:
            break
        path.append(node_id)
        if node['type'] == 'question':
            answer = decisions.get(node_id)
            if answer is None:
                current = current or node_id
                break
            node_id = node[answer]
            continue
        if node['type'] == 'end':
            if node_id not in done:
                current = current or node_id
            break
        if node_id not in done:
            current = current or node_id
            break
        node_id = node.get('next')
    return {'path': path, 'done': sorted(done), 'current': current, 'decisions': decisions}


# ---------------------------------------------------------------------------
# Tablero de prioridades
# ---------------------------------------------------------------------------
@metodo_bp.route('/prioridades')
@login_required
def priorities():
    from app.models.work_order import WorkOrder
    from app.blueprints.incidents.models import Incident
    now = datetime.utcnow()
    orders = WorkOrder.query.filter(WorkOrder.status.in_(S.OPEN_WO)).all()
    columns = []
    for code, (label, color, desc, _) in S.LEVELS.items():
        items = sorted([o for o in orders if o.priority_level == code],
                       key=lambda o: (o.priority_due_at or datetime.max, o.created_at or datetime.max))
        columns.append({'code': code, 'label': label, 'color': color, 'desc': desc, 'orders': items})
    unprioritized = sorted([o for o in orders if not o.priority_level and o.work_type != 'preventive'],
                           key=lambda o: o.created_at or datetime.max)
    incidents = Incident.query.filter(Incident.status.in_(('new', 'review'))).order_by(Incident.created_at).all()
    pending = {k: [o for o in orders if o.pending_reason == k] for k in S.PENDING_REASONS}
    return render_template('metodo/priorities.html', columns=columns, unprioritized=unprioritized,
                           incidents=incidents, pending=pending, pending_labels=S.PENDING_REASONS, now=now,
                           level_info=S.level_info)


@metodo_bp.route('/ot/<int:id>/datos', methods=['POST'])
@login_required
def order_method_data(id):
    from app.models.work_order import WorkOrder
    order = db.session.get(WorkOrder, id) or abort(404)
    reason = request.form.get('pending_reason') or None
    state = request.form.get('completion_state') or None
    order.pending_reason = reason if reason in S.PENDING_REASONS else None
    order.completion_state = state if state in S.COMPLETION_STATES else None
    if 'detected_at' in request.form:
        order.detected_at = _parse_dt(request.form.get('detected_at'))
    if 'back_in_service_at' in request.form:
        order.back_in_service_at = _parse_dt(request.form.get('back_in_service_at'))
    db.session.commit()
    _audit('Datos de gestión de OT', f'{order.number}: pendiente={order.pending_reason} cierre={order.completion_state}')
    flash('Datos de gestión actualizados.', 'success')
    return redirect(request.form.get('next') or url_for('work_orders.view_order', id=order.id))


# ---------------------------------------------------------------------------
# Ventanas de mantenimiento
# ---------------------------------------------------------------------------
@metodo_bp.route('/ventanas')
@login_required
def windows():
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    windows_list = MaintenanceWindow.query.order_by(MaintenanceWindow.starts_at.desc()).all()
    waiting = WorkOrder.query.filter(WorkOrder.status.in_(S.OPEN_WO),
                                     db.or_(WorkOrder.priority_level == 'P4', WorkOrder.pending_reason == 'parada'),
                                     WorkOrder.maintenance_window_id.is_(None)).all()
    return render_template('metodo/windows.html', windows=windows_list, waiting=waiting,
                           equipment=Equipment.query.order_by(Equipment.code).all(), statuses=WINDOW_STATUSES)


@metodo_bp.route('/ventanas/nueva', methods=['POST'])
@login_required
def window_create():
    starts = _parse_dt(request.form.get('starts_at'))
    title = (request.form.get('title') or '').strip()
    if not title or not starts:
        flash('Indica título y fecha de inicio de la ventana.', 'warning')
        return redirect(url_for('metodo.windows'))
    window = MaintenanceWindow(title=title, starts_at=starts, ends_at=_parse_dt(request.form.get('ends_at')),
                               equipment_id=request.form.get('equipment_id', type=int) or None,
                               area=(request.form.get('area') or '').strip() or None,
                               notes=request.form.get('notes'), created_by_id=current_user.id)
    db.session.add(window)
    db.session.commit()
    _audit('Ventana de mantenimiento creada', f'{title} · {starts:%d/%m/%Y %H:%M}')
    flash('Ventana de mantenimiento creada.', 'success')
    return redirect(url_for('metodo.windows'))


@metodo_bp.route('/ventanas/<int:id>/agregar', methods=['POST'])
@login_required
def window_add_orders(id):
    from app.models.work_order import WorkOrder
    window = db.session.get(MaintenanceWindow, id) or abort(404)
    ids = [int(x) for x in request.form.getlist('order_ids') if str(x).isdigit()]
    for order in WorkOrder.query.filter(WorkOrder.id.in_(ids)).all():
        order.maintenance_window_id = window.id
        order.priority_due_at = window.starts_at
        if not order.pending_reason:
            order.pending_reason = 'parada'
    db.session.commit()
    _audit('OT asignadas a ventana', f'{window.title}: {len(ids)} OT')
    flash(f'{len(ids)} OT asignadas a la ventana.', 'success')
    return redirect(url_for('metodo.windows'))


@metodo_bp.route('/ventanas/<int:id>/quitar/<int:order_id>', methods=['POST'])
@login_required
def window_remove_order(id, order_id):
    from app.models.work_order import WorkOrder
    order = db.session.get(WorkOrder, order_id) or abort(404)
    if order.maintenance_window_id == id:
        order.maintenance_window_id = None
        order.priority_due_at = S.due_for(order.priority_level, order.created_at)
        db.session.commit()
    return redirect(url_for('metodo.windows'))


@metodo_bp.route('/ventanas/<int:id>/estado', methods=['POST'])
@login_required
def window_status(id):
    window = db.session.get(MaintenanceWindow, id) or abort(404)
    status = request.form.get('status')
    if status in WINDOW_STATUSES:
        window.status = status
        db.session.commit()
        _audit('Estado de ventana', f'{window.title} → {status}')
    return redirect(url_for('metodo.windows'))


# ---------------------------------------------------------------------------
# Análisis de fallos
# ---------------------------------------------------------------------------
@metodo_bp.route('/analisis')
@login_required
def analyses():
    items = FailureAnalysis.query.order_by(FailureAnalysis.created_at.desc()).all()
    from app.models.work_order import WorkOrder
    candidates = []
    recent = (WorkOrder.query.filter(WorkOrder.status.in_(('completed', 'closed')), WorkOrder.work_type != 'preventive')
              .order_by(WorkOrder.completion_date.desc()).limit(60).all())
    for order in recent:
        reasons = S.analysis_suggested(order)
        if reasons:
            candidates.append((order, reasons))
    return render_template('metodo/analyses.html', items=items, candidates=candidates[:15])


@metodo_bp.route('/analisis/ot/<int:wo_id>', methods=['GET', 'POST'])
@login_required
def analysis(wo_id):
    from app.models.work_order import WorkOrder
    order = db.session.get(WorkOrder, wo_id) or abort(404)
    item = FailureAnalysis.query.filter_by(work_order_id=order.id).first()
    if item is None:
        if request.method == 'POST' or request.args.get('crear'):
            item = S.ensure_analysis(order, current_user, request.args.get('motivo', 'Abierto manualmente'))
        else:
            return render_template('metodo/analysis_start.html', order=order,
                                   reasons=S.analysis_suggested(order))
    if request.method == 'POST' and request.form.get('save'):
        if item.status == 'closed':
            flash('El análisis está cerrado.', 'warning')
            return redirect(url_for('metodo.analysis', wo_id=order.id))
        for field in ('symptoms', 'narrative', 'environment', 'internal_conditions', 'cause_detail',
                      'last_preventives', 'failure_history'):
            setattr(item, field, request.form.get(field))
        item.causes = [c for c in request.form.getlist('causes') if c in CAUSE_CATEGORIES]
        mech = request.form.get('failure_mechanism')
        item.failure_mechanism = mech if mech in MECHANISMS else None
        measures = []
        texts = request.form.getlist('m_text')
        owners = request.form.getlist('m_owner')
        dues = request.form.getlist('m_due')
        done_idx = set(request.form.getlist('m_done'))
        for i, text in enumerate(texts):
            if text.strip():
                measures.append({'text': text.strip(), 'owner': owners[i] if i < len(owners) else '',
                                 'due': dues[i] if i < len(dues) else '', 'done': str(i) in done_idx})
        item.measures = measures
        if item.causes and not order.cause_category:
            order.cause_category = item.causes[0]
        if item.failure_mechanism and not order.failure_mechanism:
            order.failure_mechanism = item.failure_mechanism
        db.session.commit()
        flash('Análisis guardado.', 'success')
        return redirect(url_for('metodo.analysis', wo_id=order.id))
    return render_template('metodo/analysis.html', order=order, item=item, causes=CAUSE_CATEGORIES,
                           mechanisms=MECHANISMS)


@metodo_bp.route('/analisis/ot/<int:wo_id>/pdf')
@login_required
def analysis_pdf(wo_id):
    from flask import send_file
    from app.services.sami_pdf import failure_analysis_pdf
    item = FailureAnalysis.query.filter_by(work_order_id=wo_id).first() or abort(404)
    return send_file(failure_analysis_pdf(item), mimetype='application/pdf', as_attachment=False,
                     download_name=f'analisis_fallo_{item.work_order.number}.pdf')


@metodo_bp.route('/analisis/ot/<int:wo_id>/cerrar', methods=['POST'])
@login_required
def analysis_close(wo_id):
    item = FailureAnalysis.query.filter_by(work_order_id=wo_id).first() or abort(404)
    if not item.causes or not (item.measures or []):
        flash('Para cerrar el análisis registra al menos una causa y una medida preventiva.', 'warning')
        return redirect(url_for('metodo.analysis', wo_id=wo_id))
    item.status = 'closed'
    item.closed_at = datetime.utcnow()
    item.closed_by_id = current_user.id
    if request.form.get('to_diagnostics') and item.symptoms:
        db.session.add(DiagnosticEntry(equipment_id=item.equipment_id,
                                       family=(item.equipment.category if item.equipment else None),
                                       symptom=item.symptoms.strip()[:2000],
                                       cause='; '.join(item.cause_labels) + (f' — {item.cause_detail}' if item.cause_detail else ''),
                                       solution=(item.work_order.work_performed or '').strip() or None,
                                       source_work_order_id=item.work_order_id, created_by_id=current_user.id))
    db.session.commit()
    _audit('Análisis de fallo cerrado', item.work_order.number)
    flash('Análisis cerrado.', 'success')
    return redirect(url_for('metodo.analysis', wo_id=wo_id))


# ---------------------------------------------------------------------------
# Ayudas al diagnóstico
# ---------------------------------------------------------------------------
@metodo_bp.route('/ayuda-diagnostico')
@login_required
def diagnostics():
    from app.models.equipment import Equipment
    q = (request.args.get('q') or '').strip()
    query = DiagnosticEntry.query.filter(DiagnosticEntry.is_active.is_(True))
    if q:
        like = f'%{q}%'
        query = query.filter(db.or_(DiagnosticEntry.symptom.ilike(like), DiagnosticEntry.cause.ilike(like),
                                    DiagnosticEntry.solution.ilike(like), DiagnosticEntry.element.ilike(like),
                                    DiagnosticEntry.family.ilike(like)))
    equipment_id = request.args.get('equipo', type=int)
    if equipment_id:
        query = query.filter(DiagnosticEntry.equipment_id == equipment_id)
    return render_template('metodo/diagnostics.html', items=query.order_by(DiagnosticEntry.created_at.desc()).all(),
                           q=q, equipment=Equipment.query.order_by(Equipment.code).all(), equipment_id=equipment_id)


@metodo_bp.route('/ayuda-diagnostico/nueva', methods=['POST'])
@login_required
def diagnostic_create():
    symptom = (request.form.get('symptom') or '').strip()
    if not symptom:
        flash('El síntoma es obligatorio.', 'warning')
        return redirect(url_for('metodo.diagnostics'))
    equipment_id = request.form.get('equipment_id', type=int) or None
    family = (request.form.get('family') or '').strip() or None
    if equipment_id and not family:
        from app.models.equipment import Equipment
        eq = db.session.get(Equipment, equipment_id)
        family = eq.category if eq else None
    db.session.add(DiagnosticEntry(equipment_id=equipment_id, family=family,
                                   element=(request.form.get('element') or '').strip() or None, symptom=symptom,
                                   cause=request.form.get('cause'), solution=request.form.get('solution'),
                                   source_work_order_id=request.form.get('work_order_id', type=int) or None,
                                   created_by_id=current_user.id))
    db.session.commit()
    flash('Entrada agregada a la lista de ayuda al diagnóstico.', 'success')
    return redirect(request.form.get('next') or url_for('metodo.diagnostics'))


@metodo_bp.route('/ayuda-diagnostico/<int:id>/eliminar', methods=['POST'])
@login_required
def diagnostic_delete(id):
    entry = db.session.get(DiagnosticEntry, id) or abort(404)
    entry.is_active = False
    db.session.commit()
    flash('Entrada retirada.', 'info')
    return redirect(url_for('metodo.diagnostics'))


# ---------------------------------------------------------------------------
# Indicadores
# ---------------------------------------------------------------------------
@metodo_bp.route('/indicadores')
@login_required
def kpis():
    today = datetime.utcnow()
    try:
        year, month = [int(x) for x in (request.args.get('mes') or today.strftime('%Y-%m')).split('-')]
        start, end = S.month_range(year, month)
    except Exception:
        start, end = S.month_range(today.year, today.month)
    prev_start, prev_end = S.month_range(start.year - (start.month == 1), 12 if start.month == 1 else start.month - 1)
    return render_template('metodo/kpis.html', cur=S.kpis(start, end), prev=S.kpis(prev_start, prev_end),
                           targets=S.targets(), start=start, prev_start=prev_start, levels=S.LEVELS,
                           causes=CAUSE_CATEGORIES, pending_labels=S.PENDING_REASONS)
