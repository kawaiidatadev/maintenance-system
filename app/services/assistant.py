"""Asistente de SAMI: responde preguntas en la burbuja de chat, en el análisis de confiabilidad y por MCP.

Funciona en tres modos (Configuración › Asistente de IA):

* ``local`` (por defecto, sin internet ni instalar nada): entiende preguntas frecuentes y contesta con los datos
  reales del sistema (órdenes, avisos, preventivos vencidos, existencias, equipos, paros) y con la ayuda de cada
  pantalla («¿cómo registro…?»). Siempre está disponible y es el respaldo de los otros dos.
* ``openai``: cualquier servicio compatible con la API de chat de OpenAI (ChatGPT, Azure OpenAI, Groq, DeepSeek,
  Gemini en su modo compatible, LM Studio u Ollama en un servidor de la empresa). Se configura la dirección, el
  modelo y la clave.
* ``anthropic``: Claude, con el SDK oficial de Anthropic.

Con un proveedor externo se le envía un resumen de los datos que el usuario puede ver (si el administrador lo
permite) para que conteste con información de la planta. Si el proveedor falla, contesta el modo local.
"""
import json
import re
import time
from datetime import datetime, timedelta

from app.core.catalogs import fold

PROVIDERS = (('local', 'SAMI sin IA externa (respuestas con los datos del sistema)'),
             ('openai', 'Compatible con OpenAI: ChatGPT, Azure, Groq, DeepSeek, Gemini, LM Studio, Ollama'),
             ('anthropic', 'Claude (Anthropic)'))
DEFAULT_CLAUDE_MODEL = 'claude-opus-5-5'
SYSTEM_PROMPT = (
    'Eres el asistente de SAMI, el sistema de gestión de mantenimiento industrial de la planta. Contestas en español '
    'de México, claro y breve (máximo unos 8 renglones salvo que pidan detalle), para técnicos, supervisores y '
    'operadores. Usa sólo los datos de la planta que vienen en el contexto; si algo no está ahí, dilo y explica en '
    'qué pantalla de SAMI se consulta. No inventes cifras, folios ni equipos. Para explicar cómo hacer algo, usa la '
    'ayuda de pantallas incluida y menciona el menú. No des instrucciones que se salten bloqueos de seguridad (LOTO).')


# ---------------------------------------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------------------------------------
def settings():
    from app.core.settings_schema import cfg
    from app.services.mailer import decrypt_secret
    provider = cfg('ai.provider') or 'local'
    return {
        'enabled': bool(cfg('ai.chat_enabled')),
        'provider': provider if provider in dict(PROVIDERS) else 'local',
        'base_url': (cfg('ai.base_url') or '').strip().rstrip('/'),
        'model': (cfg('ai.model') or '').strip(),
        'api_key': decrypt_secret(cfg('ai.api_key') or ''),
        'share_data': bool(cfg('ai.share_data')),
        'timeout': int(cfg('ai.timeout') or 60),
    }


def provider_label(conf=None):
    conf = conf or settings()
    if conf['provider'] == 'anthropic':
        return f"Claude · {conf['model'] or DEFAULT_CLAUDE_MODEL}"
    if conf['provider'] == 'openai':
        return conf['model'] or 'IA compatible con OpenAI'
    return 'SAMI (sin IA externa)'


class AIError(RuntimeError):
    pass


# ---------------------------------------------------------------------------------------------------------
# Proveedores externos
# ---------------------------------------------------------------------------------------------------------
def _openai_chat(conf, system, messages, max_tokens):
    import requests
    if not conf['base_url'] or not conf['model']:
        raise AIError('Falta la dirección o el modelo del proveedor compatible con OpenAI.')
    headers = {'Content-Type': 'application/json'}
    if conf['api_key']:
        headers['Authorization'] = f"Bearer {conf['api_key']}"
    body = {'model': conf['model'], 'messages': [{'role': 'system', 'content': system}] + messages, 'max_tokens': max_tokens}
    try:
        r = requests.post(conf['base_url'] + '/chat/completions', headers=headers, json=body, timeout=conf['timeout'])
    except requests.RequestException as exc:
        raise AIError(f'No hubo respuesta del proveedor ({exc.__class__.__name__}).') from exc
    if r.status_code in (401, 403):
        raise AIError('El proveedor rechazó la clave (revisa la clave de API).')
    if r.status_code == 404:
        raise AIError('El proveedor no reconoce la dirección o el modelo.')
    if r.status_code == 429:
        raise AIError('El proveedor está limitando las peticiones; intenta en un momento.')
    if r.status_code >= 400:
        raise AIError(f'El proveedor respondió con error {r.status_code}.')
    try:
        return r.json()['choices'][0]['message']['content'].strip()
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        raise AIError('La respuesta del proveedor no tiene el formato esperado.') from exc


def _anthropic_chat(conf, system, messages, max_tokens):
    try:
        import anthropic
    except ImportError as exc:
        raise AIError('Falta el componente de Claude en esta instalación.') from exc
    if not conf['api_key']:
        raise AIError('Falta la clave de API de Claude.')
    model = conf['model'] or DEFAULT_CLAUDE_MODEL
    client = anthropic.Anthropic(api_key=conf['api_key'], timeout=float(conf['timeout']), max_retries=1)
    kwargs = dict(model=model, max_tokens=max_tokens, system=system, messages=messages,
                  output_config={'effort': 'low'})          # chat de ayuda: respuestas cortas y rápidas
    try:
        if model in ('claude-opus-5-5', 'claude-fable-5-2', 'claude-fable-5-1', 'claude-opus-5', 'claude-sonnet-5-5'):
            # Si un filtro de seguridad declina, el servidor reintenta con otro modelo dentro de la misma llamada
            response = client.beta.messages.create(betas=['server-side-fallback-2026-07-01'], fallbacks='default', **kwargs)
        else:
            response = client.messages.create(**kwargs)
    except anthropic.AuthenticationError as exc:
        raise AIError('Claude rechazó la clave de API.') from exc
    except anthropic.PermissionDeniedError as exc:
        raise AIError('La clave de Claude no tiene permiso para este modelo.') from exc
    except anthropic.NotFoundError as exc:
        raise AIError(f'Claude no reconoce el modelo «{model}».') from exc
    except anthropic.RateLimitError as exc:
        raise AIError('Claude está limitando las peticiones; intenta en un momento.') from exc
    except anthropic.BadRequestError as exc:
        raise AIError(f'Claude no aceptó la petición: {exc.message}') from exc
    except anthropic.APIStatusError as exc:
        raise AIError(f'Claude respondió con error {exc.status_code}.') from exc
    except anthropic.APIConnectionError as exc:
        raise AIError('Sin conexión con Claude (revisa internet o el proxy).') from exc
    if response.stop_reason == 'refusal':
        raise AIError('Claude no quiso contestar esa pregunta.')
    text = ''.join(block.text for block in response.content if block.type == 'text').strip()
    if not text:
        raise AIError('Claude no devolvió texto.')
    return text


def complete(prompt, system=SYSTEM_PROMPT, history=None, max_tokens=2000, conf=None):
    """Pregunta directa al proveedor externo configurado. Lanza AIError si es local o falla."""
    conf = conf or settings()
    messages = []
    for item in (history or [])[-10:]:
        if item.get('role') in ('user', 'assistant') and item.get('content'):
            messages.append({'role': item['role'], 'content': str(item['content'])[:4000]})
    messages.append({'role': 'user', 'content': prompt})
    if conf['provider'] == 'openai':
        return _openai_chat(conf, system, messages, max_tokens)
    if conf['provider'] == 'anthropic':
        return _anthropic_chat(conf, system, messages, max_tokens)
    raise AIError('No hay un proveedor de IA externo configurado (Configuración › Asistente de IA).')


# ---------------------------------------------------------------------------------------------------------
# Datos de la planta (respetando lo que el usuario puede ver)
# ---------------------------------------------------------------------------------------------------------
def _can(user, module):
    try:
        return bool(user is None or user.can(module, 'ver'))
    except Exception:   # noqa: BLE001
        return False


def _url(endpoint, **kw):
    try:
        from flask import url_for
        return url_for(endpoint, **kw)
    except Exception:   # noqa: BLE001 - sin contexto de petición (MCP)
        return None


def open_orders(user=None, limit=8):
    from app.models.work_order import WorkOrder
    if not _can(user, 'work_orders'):
        return []
    q = WorkOrder.query.filter(WorkOrder.status.in_(('open', 'assigned', 'in_progress', 'completed')))
    return [{'folio': o.number, 'estado': o.status, 'prioridad': o.priority_level, 'equipo': o.equipment.code if o.equipment else None,
             'que': (o.problem_description or '')[:120], 'asignada_a': (o.assigned_to.full_name or o.assigned_to.username) if o.assigned_to else None,
             'url': _url('work_orders.view_order', id=o.id)}
            for o in q.order_by(WorkOrder.priority_due_at.is_(None), WorkOrder.priority_due_at, WorkOrder.created_at.desc()).limit(limit)]


def overdue_preventives(user=None, limit=8):
    from app.models.preventive_schedule import PreventiveSchedule
    if not _can(user, 'preventive'):
        return []
    rows = (PreventiveSchedule.query.filter(PreventiveSchedule.next_due_date < datetime.utcnow(), PreventiveSchedule.equipment_id.isnot(None))
            .order_by(PreventiveSchedule.next_due_date).limit(limit).all())
    return [{'equipo': s.equipment.code if s.equipment else None, 'plan': s.group.name if s.group else None,
             'vencio': s.next_due_date.strftime('%d/%m/%Y') if s.next_due_date else None,
             'url': _url('preventive.execute_group_for_equipment', group_id=s.group_id, equipment_id=s.equipment_id) if s.group_id else None}
            for s in rows]


def low_stock(user=None, limit=10):
    from app.blueprints.spare_parts.models import InventoryStock
    if not _can(user, 'spare_parts'):
        return []
    rows = (InventoryStock.query.filter(InventoryStock.minimum_stock > 0, InventoryStock.current_stock < InventoryStock.minimum_stock)
            .limit(limit).all())
    return [{'codigo': s.spare_part.code if s.spare_part else None, 'refaccion': s.spare_part.name if s.spare_part else None,
             'existencia': float(s.current_stock or 0), 'minimo': float(s.minimum_stock or 0), 'almacen': s.warehouse,
             'unidad': s.spare_part.unit if s.spare_part else None,
             'url': _url('spare_parts.view', id=s.spare_part_id) if s.spare_part_id else None} for s in rows]


def pending_incidents(user=None, limit=8):
    from app.blueprints.incidents.models import Incident
    if not _can(user, 'incidents'):
        return []
    rows = Incident.query.filter(Incident.status.in_(('new', 'review'))).order_by(Incident.created_at.desc()).limit(limit).all()
    return [{'folio': i.number, 'titulo': i.title, 'equipo': i.equipment.code if i.equipment else i.location,
             'afecta_produccion': bool(i.affects_production), 'url': _url('incidents.view', id=i.id)} for i in rows]


def find_equipment(text, user=None, limit=3):
    from sqlalchemy import func, or_
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    if not _can(user, 'equipment') or not text:
        return []
    words = [w for w in re.findall(r'[\w\-]{3,}', text) if w.lower() not in _STOP]
    found = []
    for w in sorted(words, key=len, reverse=True):
        like = f'%{w}%'
        for e in (Equipment.query.filter(or_(Equipment.code.ilike(like), Equipment.name.ilike(like)))
                  .order_by(func.length(Equipment.code)).limit(limit)):
            if e not in found:
                found.append(e)
        if found:
            break
    out = []
    for e in found[:limit]:
        orders = WorkOrder.query.filter(WorkOrder.equipment_id == e.id, WorkOrder.status.in_(('open', 'assigned', 'in_progress'))).count()
        fails = WorkOrder.query.filter(WorkOrder.equipment_id == e.id, WorkOrder.work_type == 'corrective',
                                       WorkOrder.created_at >= datetime.utcnow() - timedelta(days=90)).count()
        out.append({'codigo': e.code, 'nombre': e.name, 'estado': e.status, 'criticidad': e.criticality,
                    'ubicacion': e.plant_section or e.location, 'ot_abiertas': orders, 'correctivos_90_dias': fails,
                    'url': _url('equipment.view_equipment', id=e.id)})
    return out


def worst_equipment(user=None, days=90, limit=5):
    from sqlalchemy import func
    from app import db
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    if not _can(user, 'work_orders'):
        return []
    rows = (db.session.query(Equipment.code, Equipment.name, func.count(WorkOrder.id), func.coalesce(func.sum(WorkOrder.downtime_hours), 0))
            .join(WorkOrder, WorkOrder.equipment_id == Equipment.id)
            .filter(WorkOrder.work_type == 'corrective', WorkOrder.created_at >= datetime.utcnow() - timedelta(days=days))
            .group_by(Equipment.id).order_by(func.count(WorkOrder.id).desc()).limit(limit).all())
    return [{'codigo': c, 'nombre': n, 'fallas': int(k), 'horas_paro': round(float(h or 0), 1)} for c, n, k, h in rows]


def summary(user=None):
    """Cifras generales (para la IA, el MCP y la pregunta «¿cómo vamos?»)."""
    from app.blueprints.incidents.models import Incident
    from app.models.work_order import WorkOrder
    since = datetime.utcnow() - timedelta(days=30)
    out = {'fecha': datetime.utcnow().strftime('%d/%m/%Y')}
    if _can(user, 'work_orders'):
        out['ot_abiertas'] = WorkOrder.query.filter(WorkOrder.status.in_(('open', 'assigned', 'in_progress'))).count()
        out['ot_por_validar'] = WorkOrder.query.filter_by(status='completed').count()
        out['correctivos_30_dias'] = WorkOrder.query.filter(WorkOrder.work_type == 'corrective', WorkOrder.created_at >= since).count()
        out['preventivos_30_dias'] = WorkOrder.query.filter(WorkOrder.work_type == 'preventive', WorkOrder.created_at >= since).count()
    if _can(user, 'incidents'):
        out['avisos_sin_atender'] = Incident.query.filter(Incident.status.in_(('new', 'review'))).count()
    if _can(user, 'preventive'):
        from app.models.preventive_schedule import PreventiveSchedule
        out['preventivos_vencidos'] = PreventiveSchedule.query.filter(PreventiveSchedule.next_due_date < datetime.utcnow(),
                                                                      PreventiveSchedule.equipment_id.isnot(None)).count()
    if _can(user, 'spare_parts'):
        from app.blueprints.spare_parts.models import InventoryStock
        out['refacciones_bajo_minimo'] = InventoryStock.query.filter(InventoryStock.minimum_stock > 0,
                                                                     InventoryStock.current_stock < InventoryStock.minimum_stock).count()
    return out


def help_topics(text, limit=3):
    """Pantallas de SAMI cuya ayuda coincide con la pregunta: (título, qué es, cómo, url)."""
    from app.core.help import PAGES
    from app.core.navigation import iter_items
    words = {w for w in fold(text).split() if len(w) > 3 and w not in _STOP}
    if not words:
        return []
    labels = {}
    try:
        for label, endpoint in iter_items():
            labels[endpoint] = label
    except Exception:   # noqa: BLE001
        pass
    scored = []
    for endpoint, texts in PAGES.items():
        if '*' in endpoint or not isinstance(texts, (tuple, list)):
            continue
        hay = fold(' '.join([labels.get(endpoint, ''), endpoint.replace('.', ' ').replace('_', ' ')] + [str(t) for t in texts]))
        score = sum(2 if w in fold(labels.get(endpoint, '')) else 1 for w in words if w in hay)
        if score:
            scored.append((score + (3 if endpoint in labels else 0), endpoint, texts))
    scored.sort(key=lambda r: -r[0])
    out = []
    for _, endpoint, texts in scored[:limit]:
        out.append({'pantalla': labels.get(endpoint) or texts[0][:60], 'que_es': texts[0], 'como': texts[1] if len(texts) > 1 else '',
                    'url': _url(endpoint) if endpoint in labels else None})
    return out


_STOP = {fold(w) for w in ('como', 'cómo', 'donde', 'dónde', 'que', 'qué', 'cual', 'cuál', 'cuales', 'para', 'por', 'con', 'una',
                           'uno', 'los', 'las', 'del', 'esta', 'este', 'hay', 'tengo', 'quiero', 'puedo', 'hago', 'sami',
                           'sistema', 'favor', 'cuantos', 'cuántos', 'cuantas', 'cuántas', 'muestra', 'dime', 'ver',
                           'equipo', 'equipos', 'ahorita', 'hoy', 'estan', 'están', 'tiene', 'tienen')}


# ---------------------------------------------------------------------------------------------------------
# Modo local: entiende preguntas frecuentes y contesta con datos
# ---------------------------------------------------------------------------------------------------------
def _lines(items, fmt):
    return '\n'.join('• ' + fmt(i) for i in items)


def local_answer(question, user=None):
    """Devuelve (texto, enlaces). Siempre contesta algo útil."""
    q = fold(question)
    links = []

    def link(label, url):
        if url:
            links.append({'label': label, 'url': url})

    def has(*words):
        return any(w in q for w in words)

    if not q or has('hola', 'buenos dias', 'buenas', 'que puedes', 'ayuda', 'que sabes') and len(q) < 40:
        return ('Hola. Puedo decirte, con los datos de SAMI:\n• órdenes abiertas o atrasadas\n• preventivos vencidos\n'
                '• refacciones bajo mínimo o la existencia de una refacción\n• avisos sin atender\n• cómo está un equipo '
                '(escribe su código)\n• los equipos que más fallan\n• cómo hacer algo en el sistema («¿cómo registro una salida de material?»)'), links
    if has('como ', 'donde', 'pasos', 'registr', 'dar de alta', 'crear', 'capturar', 'hago para', 'se hace') and not has('cuant', 'lista'):
        topics = help_topics(question)
        if topics:
            text = 'Esto te puede servir:\n' + '\n'.join(f"• **{t['pantalla']}**: {t['que_es']} {t['como']}".strip() for t in topics)
            for t in topics:
                link(t['pantalla'], t['url'])
            return text, links
    if has('preventiv', 'vencid', 'atrasad') and not has('orden', ' ot'):
        rows = overdue_preventives(user)
        if not rows:
            return 'No hay preventivos vencidos. 👍', links
        for r in rows[:3]:
            link(f"Ejecutar {r['equipo']}", r['url'])
        return 'Preventivos vencidos (los más antiguos primero):\n' + _lines(rows, lambda r: f"{r['equipo']} · {r['plan']} · venció {r['vencio']}"), links
    if has('refacc', 'inventari', 'existenc', 'stock', 'minimo', 'almacen', 'material', 'comprar', 'queda', 'cuanto hay', 'cuanta hay'):
        from app.blueprints.spare_parts.models import InventoryStock, SparePart
        words = [w for w in q.split() if len(w) > 3 and w not in _STOP and w not in {'refaccion', 'refacciones', 'existencia', 'stock',
                                                                                     'inventario', 'minimo', 'almacen', 'material', 'cuanta', 'queda', 'quedan', 'comprar'}]
        if words and _can(user, 'spare_parts'):
            parts = []
            for w in words:
                parts = SparePart.query.filter(SparePart.name.ilike(f'%{w}%') | SparePart.code.ilike(f'%{w}%')).limit(5).all()
                if parts:
                    break
            if parts:
                def stock(p):
                    return sum(float(s.current_stock or 0) for s in InventoryStock.query.filter_by(spare_part_id=p.id))
                for p in parts[:3]:
                    link(p.code, _url('spare_parts.view', id=p.id))
                return 'Existencias:\n' + _lines(parts, lambda p: f'{p.code} · {p.name}: {stock(p):g} {p.unit or ""}'), links
        rows = low_stock(user)
        if not rows:
            return 'Ninguna refacción está por debajo de su mínimo.', links
        link('Inventario', _url('spare_parts.index'))
        return 'Refacciones por debajo del mínimo:\n' + _lines(rows, lambda r: f"{r['codigo']} · {r['refaccion']}: {r['existencia']:g} de mínimo {r['minimo']:g}"), links
    if has('aviso', 'incidenc', 'reporte', 'reportad'):
        rows = pending_incidents(user)
        if not rows:
            return 'No hay avisos esperando atención.', links
        for r in rows[:3]:
            link(r['folio'], r['url'])
        return f'Avisos sin atender ({len(rows)}):\n' + _lines(rows, lambda r: f"{r['folio']} · {r['titulo']} · {r['equipo'] or ''}" + (' · afecta producción' if r['afecta_produccion'] else '')), links
    if has('mas falla', 'mas fallan', 'peores', 'top', 'critic', 'problema', 'reincid'):
        rows = worst_equipment(user)
        if not rows:
            return 'No hay correctivos en los últimos 90 días.', links
        return 'Equipos con más correctivos en 90 días:\n' + _lines(rows, lambda r: f"{r['codigo']} · {r['nombre']}: {r['fallas']} fallas, {r['horas_paro']} h de paro"), links
    if has('orden', ' ot', 'ot ', 'trabajo', 'pendiente', 'asignad', 'abierta'):
        rows = open_orders(user)
        if has('mis ', ' mi ', 'tengo') and user is not None:
            rows = [r for r in rows if r['asignada_a'] in (getattr(user, 'full_name', None), getattr(user, 'username', None))]
        if not rows:
            return 'No hay órdenes abiertas' + (' asignadas a ti.' if has('mis ', 'tengo') else '.'), links
        for r in rows[:3]:
            link(r['folio'], r['url'])
        return f'Órdenes abiertas ({len(rows)} más urgentes):\n' + _lines(rows, lambda r: f"{r['folio']} · {r['estado']}{' · ' + r['prioridad'] if r['prioridad'] else ''} · {r['equipo'] or ''} · {r['que'][:60]}"), links
    if has('paro', 'parada', 'detenid'):
        from app.blueprints.line_stops.models import LineStop, LineStopStatus
        if _can(user, 'line_stops'):
            active = (LineStop.query.filter(LineStop.resolved_at.is_(None),
                                            LineStop.status.in_((LineStopStatus.PENDING, LineStopStatus.CONFIRMED))).limit(5).all())
            if active:
                return 'Paros activos:\n' + _lines(active, lambda s: f'{s.area} · desde {s.started_at:%H:%M} · {s.initial_comment or ""}'), links
            return 'No hay paros de línea activos.', links
    if has('como vamos', 'resumen', 'indicador', 'situacion', 'estado general', 'kpi'):
        s = summary(user)
        names = {'ot_abiertas': 'OT abiertas', 'ot_por_validar': 'OT por validar', 'correctivos_30_dias': 'correctivos (30 días)',
                 'preventivos_30_dias': 'preventivos hechos (30 días)', 'avisos_sin_atender': 'avisos sin atender',
                 'preventivos_vencidos': 'preventivos vencidos', 'refacciones_bajo_minimo': 'refacciones bajo mínimo'}
        link('Tableros', _url('tableros.index'))
        return 'Así va la planta hoy:\n' + _lines([k for k in names if k in s], lambda k: f'{names[k]}: {s[k]}'), links
    equipment = find_equipment(question, user)
    if equipment:
        for e in equipment:
            link(e['codigo'], e['url'])
        return '\n'.join(f"**{e['codigo']} · {e['nombre']}**: {e['estado']}, criticidad {e['criticidad'] or '—'}, "
                         f"{e['ot_abiertas']} OT abiertas, {e['correctivos_90_dias']} correctivos en 90 días." for e in equipment), links
    topics = help_topics(question)
    if topics:
        for t in topics:
            link(t['pantalla'], t['url'])
        return 'No tengo un dato exacto para eso, pero estas pantallas tratan el tema:\n' + \
            '\n'.join(f"• **{t['pantalla']}**: {t['que_es']}" for t in topics), links
    return ('No entendí la pregunta. Prueba con: «¿qué preventivos están vencidos?», «¿cuánta grasa queda?», «¿cómo está el '
            'CMP-01?» o «¿cómo doy de alta un equipo?». Si el administrador conecta una IA (Configuración › Asistente de '
            'IA), podré contestar preguntas más abiertas.'), links


# ---------------------------------------------------------------------------------------------------------
# Punto de entrada de la burbuja
# ---------------------------------------------------------------------------------------------------------
_RATE = {}


def allowed_rate(user_id, per_minute=20):
    now = time.time()
    hits = [t for t in _RATE.get(user_id, []) if now - t < 60]
    if len(hits) >= per_minute:
        _RATE[user_id] = hits
        return False
    hits.append(now)
    _RATE[user_id] = hits
    return True


def ask(question, user=None, history=None, page=None):
    """Respuesta para la burbuja: {'answer', 'links', 'source', 'note'}."""
    question = ' '.join(str(question or '').split())[:1500]
    conf = settings()
    text, links = local_answer(question, user)
    if conf['provider'] == 'local':
        return {'answer': text, 'links': links, 'source': 'local'}
    context = {'pantalla_actual': page, 'ayuda_relacionada': help_topics(question)}
    if conf['share_data']:
        context.update({'resumen': summary(user), 'respuesta_con_datos_del_sistema': text,
                        'equipos_mencionados': find_equipment(question, user)})
    prompt = f'Pregunta del usuario: {question}\n\nContexto de SAMI (JSON):\n{json.dumps(context, ensure_ascii=False, default=str)[:12000]}'
    try:
        answer = complete(prompt, history=history, max_tokens=1200, conf=conf)
        return {'answer': answer, 'links': links, 'source': conf['provider']}
    except AIError as exc:
        return {'answer': text, 'links': links, 'source': 'local', 'note': f'{exc} Contesté con los datos del sistema.'}
