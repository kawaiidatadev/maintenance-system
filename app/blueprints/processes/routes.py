from flask import abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.blueprints.processes import flows, processes_bp


@processes_bp.route('/')
@login_required
def index():
    cards = []
    for flow in flows.FLOWS:
        summary = flows.evaluate(flow) if flow.record is None else None
        cards.append({'flow': flow, 'summary': summary,
                      'count': len(flow.steps)})
    return render_template('processes/index.html', cards=cards)


@processes_bp.route('/<key>')
@login_required
def flow(key):
    flow_def = flows.FLOW_BY_KEY.get(key)
    if not flow_def:
        abort(404)
    record = None
    records = []
    if flow_def.record:
        records = [(r.id, flows.record_label(flow_def.record, r))
                   for r in flows.recent_records(flow_def.record)]
        record = flows.get_record(flow_def.record, request.args.get('id', type=int))
    state = flows.evaluate(flow_def, record)
    return render_template('processes/flow.html', flow=flow_def, record=record, records=records, state=state,
                           record_label=flows.record_label(flow_def.record, record) if record else '')


@processes_bp.route('/<key>/status')
@processes_bp.route('/<key>/status/<int:record_id>')
@login_required
def flow_status(key, record_id=None):
    flow_def = flows.FLOW_BY_KEY.get(key)
    if not flow_def:
        abort(404)
    record = flows.get_record(flow_def.record, record_id) if flow_def.record else None
    if flow_def.record and record_id and record is None:
        return jsonify({'ok': False, 'message': 'Registro no encontrado'}), 404
    state = flows.evaluate(flow_def, record)
    return jsonify({'ok': True, 'record': flows.record_label(flow_def.record, record) if record else '', **state})

# ---------------------------------------------------------------------------------------------------------
# Flujo de documentos (v2.20): buscar cualquier documento por su código y ver toda su cadena
# ---------------------------------------------------------------------------------------------------------
ENTITY_MODULES = {'work_order': 'work_orders', 'incident': 'incidents', 'line_stop': 'line_stops',
                  'purchase': 'purchasing', 'external_service': 'external_services', 'lockout': 'safety',
                  'reservation': 'spare_parts', 'movement': 'spare_parts', 'failure_analysis': 'metodo'}
CODE_LEGEND = [
    ('INC-', 'Aviso (incidencia)', 'Origen'), ('PL-', 'Paro de línea', 'Origen'),
    ('PLAN-', 'Plan preventivo', 'Origen'), ('OT- / PRE-', 'Orden de trabajo correctiva / preventiva', 'OT'),
    ('APR-', 'Aprobación', 'Preparación'), ('BLQ-', 'Bloqueo de seguridad', 'Preparación'),
    ('RES-', 'Reserva de material', 'Preparación'), ('OC-', 'Orden de compra', 'Preparación'),
    ('SX-', 'Servicio externo', 'Preparación'), ('MOV-', 'Movimiento de almacén (entrada o salida)', 'Ejecución'),
    ('ACF-', 'Análisis de causa de falla', 'Cierre'),
]


@processes_bp.route('/documentos')
@login_required
def documents_search():
    from app.core.doc_flow import STAGES, find_by_code
    code = (request.args.get('codigo') or '').strip()
    if code:
        entity, record = find_by_code(code)
        if record is not None:
            return redirect(url_for('processes.documents', entity=entity, id=record.id))
        flash(f'No hay ningún documento con el código «{code}». Revisa que esté completo (p. ej. OT-2026-0012).',
              'warning')
    return render_template('processes/documents_search.html', code=code, stages=STAGES, legend=CODE_LEGEND)


@processes_bp.route('/documentos/<entity>/<int:id>')
@login_required
def documents(entity, id):
    from app.core.access import can
    from app.core.doc_flow import load
    module = ENTITY_MODULES.get(entity)
    if not module:
        abort(404)
    if not can(current_user, module, 'ver'):
        abort(403)
    record = load(entity, id)
    if record is None:
        abort(404)
    return render_template('processes/documents.html', entity=entity, record=record, legend=CODE_LEGEND)


@processes_bp.route('/preventivo-vs-correctivo')
@login_required
def type_costs():
    """Cuántas OT de cada tipo, cuánto costaron, promedio por OT y qué parte fue paro (con los datos de la planta)."""
    from datetime import date, timedelta
    from app.services.costs import period_costs, type_comparison
    from app.services.money import fmt

    def _d(name, default):
        try:
            return date.fromisoformat(request.args.get(name) or '') or default
        except ValueError:
            return default
    today = date.today()
    date_from, date_to = _d('desde', today - timedelta(days=365)), _d('hasta', today)
    summary = period_costs(date_from, date_to)
    rows = type_comparison(summary)
    found = sum(1 for oc in summary.orders if getattr(oc.order, 'origin_work_order_id', None))
    return render_template('processes/type_costs.html', rows=rows, date_from=date_from, date_to=date_to,
                           currency=summary.currency, fmt=fmt, found=found, missing=len(summary.total.missing))
