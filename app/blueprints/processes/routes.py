from flask import abort, jsonify, render_template, request
from flask_login import login_required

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
