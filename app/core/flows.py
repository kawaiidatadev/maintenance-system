"""Recorridos con carriles por puesto (OT, aviso, paro de línea, orden de compra).

Cada flujo define carriles (puesto que actúa) y pasos. Un paso «decision» es una pregunta que de verdad divide el
camino y lleva sus salidas etiquetadas. Para un registro se calcula qué pasos ya se hicieron, cuál es el actual (con
quién debe actuar y la próxima acción), qué salida se tomó en cada decisión y cuáles quedaron fuera del camino.
No se muestra un porcentaje (engaña en flujos con ramas): se dice paso actual, pasos completados y resultado.
"""
from datetime import datetime

from app.core import status_catalog as sc

# id, carril, columna, texto, tipo, salidas [(etiqueta, destino)]
FLOWS = {
    'work_order': {
        'title': 'Recorrido de la orden de trabajo',
        'lanes': [('solicitante', 'Solicitante', 'Quien reporta la falla'), ('supervisor', 'Supervisor', 'Asigna y valida'),
                  ('tecnico', 'Técnico', 'Ejecuta el trabajo')],
        'nodes': [
            ('reporte', 'solicitante', 1, 'Falla reportada / OT creada', 'step', []),
            ('asignar', 'supervisor', 2, 'Asignar técnico y prioridad', 'step', []),
            ('iniciar', 'tecnico', 3, 'Iniciar el trabajo', 'step', []),
            ('ejecutar', 'tecnico', 4, 'Ejecutar y registrar lo hecho', 'step', []),
            ('validar', 'supervisor', 5, '¿El trabajo quedó bien?', 'decision', [('Sí: cerrar', 'cerrada'), ('No: devolver con motivo', 'ejecutar')]),
            ('cerrada', 'supervisor', 6, 'OT cerrada', 'end', []),
            ('cancelada', 'supervisor', 3, 'Cancelada (con motivo)', 'alt', []),
        ],
    },
    'incident': {
        'title': 'Recorrido del aviso',
        'lanes': [('solicitante', 'Persona que reporta', 'Operación, calidad, cualquiera'), ('supervisor', 'Mantenimiento', 'Revisa y decide')],
        'nodes': [
            ('reporte', 'solicitante', 1, 'Aviso reportado', 'step', []),
            ('revisar', 'supervisor', 2, 'Revisar y asignar prioridad', 'step', []),
            ('decidir', 'supervisor', 3, '¿Requiere orden de trabajo?', 'decision', [('Sí: convertir en OT', 'convertido'), ('No: cerrar o descartar con motivo', 'cerrado')]),
            ('convertido', 'supervisor', 4, 'Convertido en OT', 'end', []),
            ('cerrado', 'supervisor', 5, 'Cerrado / descartado', 'alt', []),
        ],
    },
    'line_stop': {
        'title': 'Recorrido del paro de línea',
        'lanes': [('reporta', 'Persona que reporta', 'Líder de línea'), ('supervisor', 'Supervisor', 'Confirma o descarta'),
                  ('gerencia', 'Gerencia', 'Revisa el paro confirmado'), ('mantenimiento', 'Mantenimiento', 'Resuelve')],
        'nodes': [
            ('reporte', 'reporta', 1, 'Paro reportado', 'step', []),
            ('confirma', 'supervisor', 2, '¿Se confirma el paro?', 'decision', [('Sí', 'gerencia'), ('No: registrar motivo', 'descartado')]),
            ('descartado', 'supervisor', 3, 'Descartado (con motivo)', 'alt', []),
            ('gerencia', 'gerencia', 3, 'Confirmado · revisión de gerencia', 'step', []),
            ('resolver', 'mantenimiento', 4, 'Resolver el paro', 'step', []),
            ('resuelto', 'mantenimiento', 5, 'Resuelto', 'end', []),
        ],
    },
    'purchase': {
        'title': 'Recorrido de la orden de compra',
        'lanes': [('solicitante', 'Solicitante', 'Captura la necesidad'), ('compras', 'Compras', 'Autoriza y ordena'),
                  ('almacen', 'Almacén', 'Recibe el material')],
        'nodes': [
            ('borrador', 'solicitante', 1, 'Capturar partidas', 'step', []),
            ('autoriza', 'compras', 2, '¿Se autoriza la compra?', 'decision', [('Sí: ordenar al proveedor', 'ordenada'), ('No: cancelar con motivo', 'cancelada')]),
            ('ordenada', 'compras', 3, 'Ordenada al proveedor', 'step', []),
            ('cancelada', 'compras', 4, 'Cancelada (con motivo)', 'alt', []),
            ('recibir', 'almacen', 4, '¿Llegó todo?', 'decision', [('Sí', 'recibida'), ('Parcial: esperar el resto', 'recibir')]),
            ('recibida', 'almacen', 5, 'Recibida', 'end', []),
        ],
    },
}

# estado del registro -> (pasos hechos, paso actual, salidas tomadas {decision: destino}, pasos fuera del camino)
_WO = {
    'open': (['reporte'], 'asignar', {}, ['cancelada']),
    'assigned': (['reporte', 'asignar'], 'iniciar', {}, ['cancelada']),
    'in_progress': (['reporte', 'asignar', 'iniciar'], 'ejecutar', {}, ['cancelada']),
    'completed': (['reporte', 'asignar', 'iniciar', 'ejecutar'], 'validar', {}, ['cancelada']),
    'closed': (['reporte', 'asignar', 'iniciar', 'ejecutar', 'validar', 'cerrada'], None, {'validar': 'cerrada'}, ['cancelada']),
    'cancelled': (['reporte', 'cancelada'], None, {}, ['asignar', 'iniciar', 'ejecutar', 'validar', 'cerrada']),
}
_INC = {
    'new': (['reporte'], 'revisar', {}, []),
    'review': (['reporte', 'revisar'], 'decidir', {}, []),
    'converted': (['reporte', 'revisar', 'decidir', 'convertido'], None, {'decidir': 'convertido'}, ['cerrado']),
    'closed': (['reporte', 'revisar', 'decidir', 'cerrado'], None, {'decidir': 'cerrado'}, ['convertido']),
    'discarded': (['reporte', 'revisar', 'decidir', 'cerrado'], None, {'decidir': 'cerrado'}, ['convertido']),
}
_PO = {
    'borrador': ([], 'borrador', {}, []),
    'solicitada': (['borrador'], 'autoriza', {}, []),
    'ordenada': (['borrador', 'autoriza', 'ordenada'], 'recibir', {'autoriza': 'ordenada'}, ['cancelada']),
    'parcial': (['borrador', 'autoriza', 'ordenada'], 'recibir', {'autoriza': 'ordenada', 'recibir': 'recibir'}, ['cancelada']),
    'recibida': (['borrador', 'autoriza', 'ordenada', 'recibir', 'recibida'], None, {'autoriza': 'ordenada', 'recibir': 'recibida'}, ['cancelada']),
    'cancelada': (['borrador', 'autoriza', 'cancelada'], None, {'autoriza': 'cancelada'}, ['ordenada', 'recibir', 'recibida']),
}


def _line_stop_path(s):
    st = s.status.value if hasattr(s.status, 'value') else s.status
    if st == 'PENDING':
        return ['reporte'], 'confirma', {}, []
    if st == 'DISCARDED':
        return ['reporte', 'confirma', 'descartado'], None, {'confirma': 'descartado'}, ['gerencia', 'resolver', 'resuelto']
    done = ['reporte', 'confirma'] + (['gerencia'] if s.manager_decided_at else [])
    if st == 'CONFIRMED':
        return done, 'resolver', {'confirma': 'gerencia'}, ['descartado']
    return done + ['resolver', 'resuelto'], None, {'confirma': 'gerencia'}, ['descartado']


def _who(entity, record):
    """Persona que tiene el turno ahora (si se sabe)."""
    try:
        if entity == 'work_order':
            if record.status in ('assigned', 'in_progress') and record.assigned_to:
                return sc.person(record.assigned_to)
        if entity == 'purchase' and record.responsible:
            return sc.person(record.responsible)
    except Exception:   # noqa: BLE001
        pass
    return None


def _guide_url(url, selector):
    from urllib.parse import quote
    return f'{url}{"&" if "?" in url else "?"}guia={quote(selector)}'


def _guides(entity, record):
    """Qué iluminar para completar cada paso (v2.23).

    {paso: {'here': selector en esta misma página, 'go': página donde se hace (con ?guia=campos), 'hint': texto}}.
    Los selectores usan la URL real de cada formulario (url_for), así no dependen del diseño de la página."""
    from flask import url_for
    g = {}
    try:
        if entity == 'work_order':
            edit = url_for('work_orders.edit_order', id=record.id)
            complete = url_for('work_orders.complete_order', id=record.id)
            g['asignar'] = {'go': _guide_url(edit, '[name="assigned_to_id"], [name="priority_level"]'),
                            'hint': 'Elige técnico y prioridad en la edición de la OT.'}
            g['iniciar'] = {'here': f'form[action="{url_for("work_orders.start_order", id=record.id)}"]',
                            'hint': 'Botón «Iniciar OT».'}
            g['ejecutar'] = {'here': f'a[href="{complete}"]',
                             'go': _guide_url(complete, '#work_performed, #resolution, #root_cause, #labor_hours, #downtime_hours'),
                             'hint': 'Registra lo hecho: trabajo realizado, causa, horas y resolución.'}
            g['validar'] = {'here': '[data-bs-target="#closeOrderModal"]', 'hint': 'Revisa y cierra la OT (o devuélvela con motivo).'}
        elif entity == 'incident':
            g['revisar'] = {'here': f'form[action="{url_for("incidents.update", id=record.id)}"]',
                            'hint': 'Clasifica el aviso: prioridad y categoría.'}
            g['decidir'] = {'here': f'form[action="{url_for("incidents.convert", id=record.id)}"], '
                                    f'form[action="{url_for("incidents.change_status", id=record.id)}"]',
                            'hint': 'Conviértelo en OT o ciérralo/descártalo con motivo.'}
        elif entity == 'line_stop':
            g['confirma'] = {'here': '#decision', 'hint': 'Aceptar o descartar el paro (o avisar al siguiente nivel).'}
            g['gerencia'] = {'here': '#decision', 'hint': 'Revisión de gerencia del paro confirmado.'}
            g['resolver'] = {'here': '#finalizar', 'hint': 'Registra la resolución para reanudar la línea.'}
        elif entity == 'purchase':
            status = url_for('compras.order_status', po_id=record.id)
            g['borrador'] = {'here': f'form[action="{status}"]', 'hint': 'Completa las partidas y envía la solicitud.'}
            g['autoriza'] = {'here': f'form[action="{status}"]', 'hint': 'Autoriza y ordena al proveedor, o cancela con motivo.'}
            g['recibir'] = {'here': f'form[action="{url_for("compras.order_receive", po_id=record.id)}"]',
                            'hint': 'Captura lo recibido de cada partida.'}
    except Exception:   # noqa: BLE001 - sin contexto de petición no hay guía
        return {}
    return g


def _sources(entity, record):
    """De dónde salió el dato de cada paso hecho: el documento de origen o el renglón del historial (v2.23)."""
    from flask import url_for
    src = {}
    try:
        if entity == 'work_order':
            origin = None
            try:
                from app.blueprints.incidents.models import Incident
                inc = Incident.query.filter_by(work_order_id=record.id).first()
                origin = url_for('incidents.view', id=inc.id) if inc else None
            except Exception:   # noqa: BLE001
                origin = None
            if origin is None:
                try:
                    from app.blueprints.line_stops.models import LineStop
                    stop = LineStop.query.filter_by(work_order_id=record.id).first()
                    origin = url_for('line_stops.detail', id=stop.id) if stop else None
                except Exception:   # noqa: BLE001
                    origin = None
            if origin:
                src['reporte'] = origin
        elif entity == 'incident' and getattr(record, 'work_order_id', None):
            src['convertido'] = url_for('work_orders.view_order', id=record.work_order_id)
        elif entity == 'line_stop':
            if getattr(record, 'incident_id', None):
                src['reporte'] = url_for('incidents.view', id=record.incident_id)
            if getattr(record, 'work_order_id', None):
                src['resolver'] = src['resuelto'] = url_for('work_orders.view_order', id=record.work_order_id)
        elif entity == 'purchase' and getattr(record, 'work_order_id', None):
            src['borrador'] = url_for('work_orders.view_order', id=record.work_order_id)
    except Exception:   # noqa: BLE001
        return {}
    return src


def build(entity, record):
    flow = FLOWS[entity]
    guides = _guides(entity, record)
    sources = _sources(entity, record)
    parallel = set()
    if entity == 'work_order':
        done, current, taken, skipped = _WO.get(record.status, ([], None, {}, []))
        status = record.status
    elif entity == 'incident':
        done, current, taken, skipped = _INC.get(record.status, ([], None, {}, []))
        status = record.status
    elif entity == 'purchase':
        done, current, taken, skipped = _PO.get(record.status, ([], None, {}, []))
        status = record.status
    else:
        done, current, taken, skipped = _line_stop_path(record)
        status = record.status.value if hasattr(record.status, 'value') else record.status
        if status == 'CONFIRMED' and not record.manager_decided_at:
            parallel = {'gerencia'}
    label, meaning, who_role, nxt = sc.info(entity, status)
    cols = max(n[2] for n in flow['nodes'])
    titles = {n[0]: n[3] for n in flow['nodes']}
    lanes = []
    lane_names = {}
    if entity == 'line_stop':   # nombres de puesto de la empresa (v2.21)
        try:
            from app.blueprints.line_stops.catalog import function_names
            fn = function_names()
            lane_names = {'reporta': (None, fn['line_leader']), 'supervisor': (fn['supervisor'], None),
                          'gerencia': (fn['manager'], None)}
        except Exception:   # noqa: BLE001
            lane_names = {}
    for key, name, hint in flow['lanes']:
        new_name, new_hint = lane_names.get(key, (None, None))
        name, hint = new_name or name, new_hint or hint
        nodes = []
        for nid, lane, col, text, kind, outs in flow['nodes']:
            if lane != key:
                continue
            state = 'current' if nid == current else 'done' if nid in done else 'parallel' if nid in parallel else 'skipped' if nid in skipped else 'next'
            nodes.append({'id': nid, 'col': col, 'text': text, 'kind': kind, 'state': state,
                          'state_text': {'current': 'Paso actual', 'done': 'Hecho', 'skipped': 'Fuera del camino', 'next': 'Siguiente',
                                         'parallel': 'Pendiente · en paralelo'}[state],
                          'outs': [(o, dest, taken.get(nid) == dest) for o, dest in outs],
                          'guide': guides.get(nid) if state in ('current', 'parallel') else None,
                          'source': sources.get(nid) if state == 'done' else None})
        lanes.append({'key': key, 'name': name, 'hint': hint, 'nodes': nodes,
                      'turn': key == next((n[1] for n in flow['nodes'] if n[0] == current), None)})
    result = titles.get(done[-1]) if not current and done else None
    extra = None
    if entity == 'line_stop' and getattr(record, 'started_at', None):
        from datetime import datetime
        end = record.resolved_at or (record.supervisor_decided_at if status == 'DISCARDED' else None) or datetime.utcnow()
        extra = ('Tiempo detenido' if not record.resolved_at and status != 'DISCARDED' else 'Duración del paro', sc.human_delta(end - record.started_at))
    return {'entity': entity, 'title': flow['title'], 'extra': extra, 'cols': cols, 'lanes': lanes, 'current': titles.get(current),
            'current_id': current, 'done_count': len([d for d in done if d in titles]), 'result': result,
            'who_role': who_role, 'who': _who(entity, record), 'next': nxt, 'status': status}


def history(entity, record):
    """[(fecha, actor, qué pasó, comentario)] de cada transición."""
    out = []
    try:
        if entity in ('work_order', 'incident'):
            from app.core.states import history as state_history
            for h in reversed(state_history(entity, record.id)):
                frm = sc.info(entity, h.from_state)[0] if h.from_state else 'Creado'
                out.append((h.created_at, h.username, f'{frm} → {sc.info(entity, h.to_state)[0]}', h.reason))
        elif entity == 'line_stop':
            ACTIONS = {'created': 'Paro reportado', 'supervisor_confirmed': 'Supervisor confirmó', 'supervisor_discarded': 'Supervisor descartó',
                       'manager_confirmed': 'Gerencia confirmó', 'manager_discarded': 'Gerencia descartó', 'resolved': 'Resuelto',
                       'cancelled': 'Cancelado'}
            rows = sorted(record.history or [], key=lambda x: x.timestamp or datetime.min)
            for h in rows:
                out.append((h.timestamp, sc.person(h.user) if h.user else '', ACTIONS.get(h.action, h.action.replace('_', ' ').capitalize()), h.comment))
            if not rows:   # paros sin bitácora: se reconstruye con las fechas de cada decisión
                r = record
                if r.started_at:
                    out.append((r.started_at, sc.person(r.started_by) if r.started_by else '', 'Paro reportado', r.initial_comment))
                if r.supervisor_decided_at:
                    out.append((r.supervisor_decided_at, sc.person(r.supervisor) if r.supervisor else '',
                                'Supervisor confirmó' if r.supervisor_decision else 'Supervisor descartó', r.supervisor_comment))
                if r.manager_decided_at:
                    out.append((r.manager_decided_at, sc.person(r.manager) if r.manager else '',
                                'Gerencia confirmó' if r.manager_decision else 'Gerencia descartó', r.manager_comment))
                if r.resolved_at:
                    out.append((r.resolved_at, sc.person(r.resolved_by) if r.resolved_by else '', 'Resuelto', r.resolution_comment))
        elif entity == 'purchase':
            for when, what, who, note in record.history():
                out.append((when, sc.person(who) if who else '', what, note))
    except Exception:   # noqa: BLE001
        pass
    return out


def install(app):
    app.jinja_env.globals.update(flow_build=build, flow_history=history)
