"""Planificador de mantenimiento (calendario rediseñado).

Endpoints JSON que alimentan la página ``preventive.calendar``:
  - calendar_feed      eventos (preventivos + proyecciones, OTs abiertas, incidencias)
  - calendar_kpis      indicadores de cabecera
  - calendar_timeline  línea de tiempo por equipo (semanas)
  - calendar_heatmap   mapa de carga de los próximos 90 días
  - calendar_reschedule  reprogramación por arrastrar y soltar
  - calendar_ics       exportación iCalendar (Outlook / Google)
"""
from collections import defaultdict
from datetime import date, datetime, timedelta

from flask import Response, jsonify, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.blueprints.preventive import preventive_bp
from app.models.preventive_schedule import PreventiveSchedule, ScheduleHistory
from app.services import schedule_service

MANAGERS = ('admin', 'supervisor')
COLORS = {
    'overdue': '#dc3545',
    'soon': '#9ec5fe',   # azul tranquilo: «se acerca» no es una alerta (sólo «vencida» usa rojo)
    'ok': '#198754',
    'projected': '#7fbf9a',
    'work_order': '#0d6efd',
    'incident': '#7b3fe4',
}
STATUS_LABELS = {'overdue': 'Vencida', 'soon': 'Próxima', 'ok': 'En plazo', 'projected': 'Proyectada'}


# ---------------------------------------------------------------------------
# Configuración (tolerante a que el centro de configuración no esté disponible)
# ---------------------------------------------------------------------------
def _cfg(key, default):
    try:
        from app.core.settings_schema import cfg
        value = cfg(key)
        return default if value is None or value == '' else value
    except Exception:
        return default


def planner_config():
    week_start = str(_cfg('calendar.week_start', '1'))
    return {
        'default_view': _cfg('calendar.default_view', 'dayGridMonth'),
        'week_start': 0 if week_start == '0' else 1,
        'show_work_orders': bool(_cfg('calendar.show_work_orders', True)),
        'show_incidents': bool(_cfg('calendar.show_incidents', True)),
        'can_drag': bool(_cfg('calendar.drag_reschedule', True)) and getattr(current_user, 'role', None) in MANAGERS,
        'require_reason': bool(_cfg('preventive.require_reason', True)),
        'max_postpone_days': int(_cfg('preventive.max_postpone_days', 60)),
        'timeline_weeks': int(_cfg('calendar.timeline_weeks', 12)),
        'daily_capacity': max(1, int(_cfg('calendar.daily_capacity', 6))),
        'colors': COLORS,
    }


@preventive_bp.context_processor
def _planner_context():
    return {'planner_config': planner_config}


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def _parse_day(value, fallback):
    if not value:
        return fallback
    try:
        return datetime.fromisoformat(value[:10]).date()
    except ValueError:
        return fallback


def _status_key(days_left, tolerance):
    if days_left < 0:
        return 'overdue'
    if days_left <= tolerance:
        return 'soon'
    return 'ok'


def _occurrences(schedule, until):
    """Fecha programada real + proyecciones según la frecuencia del grupo hasta ``until``."""
    group = schedule.group
    current = schedule.next_due_date.date()
    yield current, False
    if not group or not group.freq_value:
        return
    guard = 0
    while guard < 400:
        guard += 1
        current = schedule_service.add_frequency(current, group.freq_type, group.freq_value).date()
        if current > until:
            return
        yield current, True


def _schedule_payload(schedule, today):
    group, equipment = schedule.group, schedule.equipment
    days_left, _, status_text = schedule_service.status_for(schedule, today)
    tolerance = group.tolerance_days if group.tolerance_days is not None else 2
    status = _status_key(days_left, tolerance)
    responsible = group.assigned_to.username if group.assigned_to else group.responsible_role_es
    return {
        'schedule_id': schedule.id,
        'group_id': group.id,
        'group_name': group.name,
        'equipment_id': equipment.id,
        'equipment_code': equipment.code,
        'equipment_name': equipment.name,
        'location': equipment.location or '',
        'frequency': group.frequency_suggested,
        'tolerance': tolerance,
        'responsible': responsible,
        'responsible_role': group.responsible_role,
        'last_execution': schedule.last_execution_date.strftime('%d/%m/%Y') if schedule.last_execution_date else None,
        'next_due': schedule.next_due_date.strftime('%Y-%m-%d'),
        'days_left': days_left,
        'status': status,
        'status_text': status_text,
        'postponed': bool(schedule.is_postponed),
        'postpone_reason': schedule.postpone_reason or '',
        'requires_shutdown': bool(group.requires_shutdown),
        'urls': {
            'execute': url_for('preventive.execute_group_for_equipment', group_id=group.id, equipment_id=equipment.id),
            'reschedule_group': url_for('preventive.group_reschedule', group_id=group.id),
            'equipment': url_for('equipment.view_equipment', id=equipment.id),
            'history': url_for('preventive.schedule_history', schedule_id=schedule.id),
        },
    }


def _visible():
    return schedule_service.visible_schedules(current_user)


# ---------------------------------------------------------------------------
# Eventos
# ---------------------------------------------------------------------------
@preventive_bp.route('/planner/lista')
@login_required
def planner_list():
    """El calendario como lista: vencidos primero, luego próximos; por atraso, criticidad o responsable."""
    today = datetime.utcnow().date()
    horizon = max(7, min(120, request.args.get('dias', type=int) or 30))
    order = request.args.get('orden', 'atraso')
    rows = []
    for s in _visible():
        if not s.next_due_date or not s.group or not s.equipment:
            continue
        p = _schedule_payload(s, today)
        if p['days_left'] > horizon:
            continue
        p['criticality'] = s.equipment.criticality or '—'
        rows.append(p)
    crit_rank = {'A': 0, 'B': 1, 'C': 2}
    keys = {
        'atraso': lambda r: (r['days_left'], crit_rank.get(r['criticality'], 3)),
        'criticidad': lambda r: (crit_rank.get(r['criticality'], 3), r['days_left']),
        'responsable': lambda r: ((r['responsible'] or 'zzz').lower(), r['days_left']),
    }
    rows.sort(key=keys.get(order, keys['atraso']))
    overdue = [r for r in rows if r['status'] == 'overdue']
    upcoming = [r for r in rows if r['status'] != 'overdue']
    load = {}
    for r in rows:
        d = load.setdefault(r['responsible'] or 'Sin responsable', {'overdue': 0, 'soon': 0, 'ok': 0})
        d[r['status'] if r['status'] in d else 'ok'] += 1
    load = sorted(load.items(), key=lambda kv: (-kv[1]['overdue'], -(kv[1]['soon'] + kv[1]['ok'])))
    return render_template('preventive/planner_list.html', overdue=overdue, upcoming=upcoming, load=load, order=order,
                           horizon=horizon, today=today)


@preventive_bp.route('/planner/feed')
@login_required
def calendar_feed():
    today = datetime.utcnow().date()
    start = _parse_day(request.args.get('start'), today - timedelta(days=31))
    end = _parse_day(request.args.get('end'), today + timedelta(days=62))
    layers = set((request.args.get('layers') or 'preventive,projected,work_orders,incidents').split(','))
    config = planner_config()
    events = []

    for schedule in _visible():
        info = _schedule_payload(schedule, today)
        for day, projected in _occurrences(schedule, end):
            if day < start or day > end:
                continue
            if projected and 'projected' not in layers:
                continue
            if not projected and 'preventive' not in layers:
                continue
            status = 'projected' if projected else info['status']
            events.append({
                'id': f"s{schedule.id}-{day.isoformat()}",
                'title': f"{info['equipment_code']} · {info['group_name']}",
                'start': day.isoformat(),
                'allDay': True,
                'backgroundColor': COLORS[status],
                'borderColor': COLORS[status],
                'textColor': '#1b1b1b' if status in ('soon', 'projected') else '#ffffff',
                'editable': bool(config['can_drag'] and not projected),
                'classNames': ['sami-ev', f'sami-{status}'] + (['sami-projected'] if projected else []),
                'extendedProps': {**info, 'type': 'preventive', 'projected': projected, 'event_status': status},
            })

    if config['show_work_orders'] and 'work_orders' in layers:
        from app.models.work_order import WorkOrder
        query = WorkOrder.query.filter(WorkOrder.status.in_(('open', 'assigned', 'in_progress')),
                                       WorkOrder.work_type == 'corrective')
        if current_user.role not in MANAGERS:
            query = query.filter(WorkOrder.assigned_to_id == current_user.id)
        for order in query.all():
            when = (order.start_date or order.created_at or datetime.utcnow()).date()
            if when < start or when > end:
                continue
            code = order.equipment.code if order.equipment else (order.temporary_location or 'Sin equipo')
            events.append({
                'id': f'wo{order.id}',
                'title': f'OT {order.number} · {code}',
                'start': when.isoformat(),
                'allDay': True,
                'backgroundColor': COLORS['work_order'],
                'borderColor': COLORS['work_order'],
                'editable': False,
                'classNames': ['sami-ev', 'sami-work_order'],
                'extendedProps': {
                    'type': 'work_order', 'event_status': 'work_order', 'number': order.number,
                    'equipment_id': order.equipment_id, 'equipment_code': code,
                    'equipment_name': order.equipment.name if order.equipment else (order.temporary_description or ''),
                    'status_text': order.status, 'description': (order.problem_description or '')[:300],
                    'assigned': order.assigned_to.username if order.assigned_to else 'Sin asignar',
                    'urls': {'view': url_for('work_orders.view_order', id=order.id)},
                },
            })

    if config['show_incidents'] and 'incidents' in layers:
        try:
            from app.blueprints.incidents.models import Incident
            incidents = Incident.query.filter(Incident.status.in_(('new', 'review'))).all()
        except Exception:
            incidents = []
        for inc in incidents:
            when = (inc.created_at or datetime.utcnow()).date()
            if when < start or when > end:
                continue
            events.append({
                'id': f'inc{inc.id}',
                'title': f'{inc.number} · {inc.title}',
                'start': when.isoformat(),
                'allDay': True,
                'backgroundColor': COLORS['incident'],
                'borderColor': COLORS['incident'],
                'editable': False,
                'classNames': ['sami-ev', 'sami-incident'],
                'extendedProps': {
                    'type': 'incident', 'event_status': 'incident', 'number': inc.number,
                    'equipment_id': inc.equipment_id,
                    'equipment_code': inc.equipment.code if inc.equipment else (inc.location or ''),
                    'equipment_name': inc.equipment.name if inc.equipment else '',
                    'status_text': inc.status_label, 'priority': inc.priority_label,
                    'description': (inc.description or '')[:300],
                    'urls': {'view': url_for('incidents.view', id=inc.id)},
                },
            })
    return jsonify(events)


# ---------------------------------------------------------------------------
# Indicadores
# ---------------------------------------------------------------------------
@preventive_bp.route('/planner/kpis')
@login_required
def calendar_kpis():
    today = datetime.utcnow().date()
    week_start_cfg = planner_config()['week_start']
    offset = (today.weekday() + 1) % 7 if week_start_cfg == 0 else today.weekday()
    week_begin = today - timedelta(days=offset)
    week_end = week_begin + timedelta(days=6)
    overdue = this_week = next30 = 0
    for schedule in _visible():
        due = schedule.next_due_date.date()
        if due < today:
            overdue += 1
        if week_begin <= due <= week_end and due >= today:
            this_week += 1
        if today <= due <= today + timedelta(days=30):
            next30 += 1

    # Cumplimiento: ejecuciones de los últimos 30 días realizadas dentro de la tolerancia
    since = datetime.utcnow() - timedelta(days=30)
    visible_ids = {s.id for s in _visible()} if current_user.role not in MANAGERS else None
    entries = (ScheduleHistory.query.filter(ScheduleHistory.changed_at >= since,
                                            ScheduleHistory.notes.like('Ejecución registrada%')).all())
    on_time = total = 0
    for entry in entries:
        if visible_ids is not None and entry.schedule_id not in visible_ids:
            continue
        if not entry.old_next_date or not entry.new_last_execution_date:
            continue
        schedule = entry.schedule
        tolerance = schedule.group.tolerance_days if schedule and schedule.group and schedule.group.tolerance_days is not None else 2
        total += 1
        if entry.new_last_execution_date.date() <= entry.old_next_date.date() + timedelta(days=tolerance):
            on_time += 1
    compliance = round(100 * on_time / total) if total else None
    return jsonify({'overdue': overdue, 'this_week': this_week, 'next_30': next30,
                    'compliance': compliance, 'executions_30': total, 'on_time_30': on_time})


# ---------------------------------------------------------------------------
# Línea de tiempo por equipo y mapa de carga
# ---------------------------------------------------------------------------
@preventive_bp.route('/planner/timeline')
@login_required
def calendar_timeline():
    config = planner_config()
    today = datetime.utcnow().date()
    weeks = max(4, min(52, request.args.get('weeks', type=int) or config['timeline_weeks']))
    offset = (today.weekday() + 1) % 7 if config['week_start'] == 0 else today.weekday()
    first = today - timedelta(days=offset)
    last = first + timedelta(days=weeks * 7 - 1)
    columns = [{'start': (first + timedelta(days=7 * i)).isoformat(),
                'label': (first + timedelta(days=7 * i)).strftime('%d/%m'),
                'iso_week': (first + timedelta(days=7 * i)).isocalendar()[1],
                'current': i == 0} for i in range(weeks)]
    severity = {'overdue': 3, 'soon': 2, 'ok': 1, 'projected': 0}
    rows = {}
    for schedule in _visible():
        info = _schedule_payload(schedule, today)
        row = rows.setdefault(info['equipment_id'], {
            'equipment_id': info['equipment_id'], 'equipment_code': info['equipment_code'],
            'equipment_name': info['equipment_name'], 'location': info['location'],
            'groups': set(), 'responsibles': set(), 'statuses': set(), 'cells': defaultdict(list)})
        row['groups'].add(info['group_id'])
        row['responsibles'].add(info['responsible_role'] or '')
        row['statuses'].add(info['status'])
        for day, projected in _occurrences(schedule, last):
            index = 0 if day < first else (day - first).days // 7
            if index >= weeks:
                continue
            status = 'projected' if projected else info['status']
            row['cells'][index].append({'schedule_id': info['schedule_id'], 'group_name': info['group_name'],
                                        'date': day.isoformat(), 'status': status, 'projected': projected})
    result = []
    for row in sorted(rows.values(), key=lambda r: r['equipment_code']):
        cells = []
        for i in range(weeks):
            items = row['cells'].get(i, [])
            worst = max((it['status'] for it in items), key=lambda s: severity[s], default=None)
            cells.append({'count': len(items), 'status': worst, 'items': items})
        result.append({**{k: row[k] for k in ('equipment_id', 'equipment_code', 'equipment_name', 'location')},
                       'groups': sorted(row['groups']), 'responsibles': sorted(row['responsibles']),
                       'statuses': sorted(row['statuses']), 'cells': cells})
    return jsonify({'columns': columns, 'rows': result, 'colors': COLORS})


@preventive_bp.route('/planner/heatmap')
@login_required
def calendar_heatmap():
    config = planner_config()
    today = datetime.utcnow().date()
    days = max(30, min(366, request.args.get('days', type=int) or 90))
    until = today + timedelta(days=days - 1)
    counts = defaultdict(int)
    overdue = 0
    for schedule in _visible():
        for day, _projected in _occurrences(schedule, until):
            if day < today:
                overdue += 1
                counts[today.isoformat()] += 1  # lo vencido se suma a la carga de hoy
            elif day <= until:
                counts[day.isoformat()] += 1
    capacity = config['daily_capacity']
    series = []
    for i in range(days):
        d = today + timedelta(days=i)
        c = counts.get(d.isoformat(), 0)
        series.append({'date': d.isoformat(), 'weekday': d.weekday(), 'count': c,
                       'ratio': round(c / capacity, 2), 'over': c > capacity})
    peak = max(series, key=lambda s: s['count'], default=None)
    return jsonify({'capacity': capacity, 'days': series, 'overdue': overdue,
                    'over_capacity_days': sum(1 for s in series if s['over']),
                    'peak': peak, 'total': sum(s['count'] for s in series)})


# ---------------------------------------------------------------------------
# Reprogramar arrastrando
# ---------------------------------------------------------------------------
@preventive_bp.route('/planner/reschedule', methods=['POST'])
@login_required
def calendar_reschedule():
    config = planner_config()
    if not config['can_drag']:
        return jsonify({'ok': False, 'message': 'No tienes permiso para reprogramar desde el calendario.'}), 403
    data = request.get_json(silent=True) or request.form
    schedule = db.session.get(PreventiveSchedule, int(data.get('schedule_id') or 0))
    if not schedule or not schedule.group or not schedule_service.user_can_see(schedule.group, current_user):
        return jsonify({'ok': False, 'message': 'Programa no encontrado.'}), 404
    try:
        new_date = datetime.fromisoformat(str(data.get('new_date'))[:10])
    except ValueError:
        return jsonify({'ok': False, 'message': 'Fecha inválida.'}), 400
    reason = (data.get('reason') or '').strip()
    if config['require_reason'] and not reason:
        return jsonify({'ok': False, 'message': 'Indica el motivo de la reprogramación.'}), 400
    delta = abs((new_date.date() - schedule.next_due_date.date()).days)
    if delta > config['max_postpone_days']:
        return jsonify({'ok': False, 'message': f"El cambio ({delta} días) excede el máximo permitido "
                                                f"({config['max_postpone_days']} días)."}), 400
    if not schedule_service.reschedule(schedule, current_user.id, new_date=new_date,
                                       reason=reason or 'Reprogramado desde el calendario'):
        return jsonify({'ok': True, 'changed': False})
    db.session.commit()
    try:
        schedule_service.notify_rescheduled([schedule], reason, actor_id=current_user.id)
    except Exception:
        db.session.rollback()
    payload = _schedule_payload(schedule, datetime.utcnow().date())
    return jsonify({'ok': True, 'changed': True, 'schedule': payload})


# ---------------------------------------------------------------------------
# Exportar iCalendar
# ---------------------------------------------------------------------------
def _ics_escape(text):
    return (str(text or '').replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,')
            .replace('\r', '').replace('\n', '\\n'))


@preventive_bp.route('/planner/preventivos.ics')
@login_required
def calendar_ics():
    today = datetime.utcnow().date()
    until = today + timedelta(days=request.args.get('days', type=int) or 180)
    stamp = datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')
    host = request.host.split(':')[0] or 'sami'
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//SAMI//Planificador de mantenimiento//ES',
             'CALSCALE:GREGORIAN', 'METHOD:PUBLISH', 'X-WR-CALNAME:SAMI · Mantenimiento preventivo']
    for schedule in _visible():
        info = _schedule_payload(schedule, today)
        for day, projected in _occurrences(schedule, until):
            if day > until:
                continue
            lines += [
                'BEGIN:VEVENT',
                f'UID:sami-{schedule.id}-{day.strftime("%Y%m%d")}@{host}',
                f'DTSTAMP:{stamp}',
                f'DTSTART;VALUE=DATE:{day.strftime("%Y%m%d")}',
                f'DTEND;VALUE=DATE:{(day + timedelta(days=1)).strftime("%Y%m%d")}',
                f'SUMMARY:{_ics_escape(info["equipment_code"] + " · " + info["group_name"])}',
                'DESCRIPTION:' + _ics_escape(
                    f'Equipo: {info["equipment_code"]} - {info["equipment_name"]}\n'
                    f'Frecuencia: {info["frequency"]}\nResponsable: {info["responsible"]}\n'
                    f'Estado: {"Proyectada" if projected else info["status_text"]}'),
                f'LOCATION:{_ics_escape(info["location"])}',
                f'CATEGORIES:{"Proyectada" if projected else STATUS_LABELS[info["status"]]}',
                'END:VEVENT',
            ]
    lines.append('END:VCALENDAR')
    body = '\r\n'.join(lines) + '\r\n'
    return Response(body, mimetype='text/calendar',
                    headers={'Content-Disposition': 'attachment; filename=sami_preventivos.ics'})
