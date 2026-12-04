"""Estado de la ruta de implantación (con caché corta: se consulta en cada pantalla)."""
import time

from flask import current_app

from app import db
from app.blueprints.implantacion.models import ImplStep
from app.blueprints.implantacion.steps import PHASES

_TTL = 60


def invalidate():
    current_app.extensions.pop('sami_guide', None)


def overview(fresh=False):
    """{'phases': […], 'done', 'total', 'progress', 'current': paso siguiente o None}."""
    cached = current_app.extensions.get('sami_guide')
    if cached and not fresh and time.time() - cached[0] < _TTL:
        return cached[1]
    tracks = {t.step_key: t for t in ImplStep.query.all()}
    phases, current, done_total, total = [], None, 0, 0
    number = 0
    for pi, phase in enumerate(PHASES):
        items, done_phase = [], 0
        for si, step in enumerate(phase.steps):
            number += 1
            track = tracks.get(step.key)
            done_n, goal, text = 0, 0, ''
            if step.check:
                try:
                    done_n, goal, text = step.check()
                except Exception:
                    db.session.rollback()
                    current_app.logger.exception('Paso %s', step.key)
                    text = 'No se pudo verificar'
            status = track.status if track and track.status else None
            auto_done = bool(step.check) and goal > 0 and done_n >= goal
            is_done = status in ('done', 'na') or auto_done
            item = {'key': step.key, 'title': step.title, 'why': step.why, 'how': list(step.how), 'who': step.who,
                    'endpoint': step.endpoint, 'args': dict(step.args), 'action': step.action, 'output': step.output,
                    'module': step.module, 'auto': bool(step.check), 'code': f'{pi + 1}.{si + 1}', 'n': number,
                    'done': is_done, 'na': status == 'na', 'text': text,
                    'pct': 100 if is_done else (int(100 * done_n / goal) if goal else 0),
                    'responsible': track.responsible if track else None, 'due': track.due_date if track else None,
                    'notes': track.notes if track else None, 'phase': phase.title, 'phase_key': phase.key,
                    'status': status, 'manual': bool(status),
                    'by': ((track.updated_by.full_name or track.updated_by.username) if track and track.updated_by else None),
                    'at': track.updated_at if track else None}
            if is_done:
                done_phase += 1
            elif current is None:
                current = item
            items.append(item)
        done_total += done_phase
        total += len(items)
        phases.append({'key': phase.key, 'title': phase.title, 'goal': phase.goal, 'duration': phase.duration, 'icon': phase.icon,
                       'n': pi + 1, 'steps': items, 'done': done_phase, 'total': len(items),
                       'pct': int(100 * done_phase / len(items))})
    seen = False
    for p in phases:
        if p['done'] == p['total']:
            p['state'] = 'done'
        elif not seen:
            p['state'], seen = 'current', True
        else:
            p['state'] = 'next'
    result = {'phases': phases, 'done': done_total, 'total': total, 'progress': int(100 * done_total / total), 'current': current}
    current_app.extensions['sami_guide'] = (time.time(), result)
    return result


def banner(endpoint):
    """Paso de la ruta que corresponde a la pantalla actual (para la franja de ayuda)."""
    data = overview()
    for p in data['phases']:
        for s in p['steps']:
            if not s['done'] and s['endpoint'] == endpoint and s is data['current']:
                return s
    return None


def score(answers):
    from app.blueprints.implantacion.steps import AUDIT
    scores, total_sum, total_n = {}, 0, 0
    for key, _, questions in AUDIT:
        values = [int(answers[f'{key}_{i}']) for i in range(len(questions))]
        scores[key] = round(100 * sum(values) / (3 * len(values)), 1)
        total_sum += sum(values)
        total_n += 3 * len(values)
    return scores, round(100 * total_sum / total_n, 1)
