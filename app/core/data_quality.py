"""Calidad de lo que se captura: formato, validaciones y listas de valores.

1. **Formato** (antes de cada guardado): espacios sobrantes, caracteres invisibles, códigos en mayúsculas con guiones,
   correos en minúsculas, teléfonos legibles, montos sin símbolos y nombres de catálogo con su escritura oficial
   («siemens» → «Siemens» si ya existe). Nunca cambia el significado; si el cambio es visible, se avisa y el valor
   original queda en la bitácora.
2. **Validaciones** por formulario: obligatorios, longitudes, rangos, fechas en orden, códigos que no se repiten.
   Si algo falla no se guarda nada y la pantalla regresa con lo capturado.
3. **Listas** (catálogos): fabricantes, marcas, proveedores, categorías, ubicaciones, unidades… Se administran en
   Administrar › Listas de valores y se sugieren al escribir.

Las mismas reglas se envían al navegador (static/js/forms.js) para avisar antes de enviar.
"""
import re
import unicodedata
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Formato
# ---------------------------------------------------------------------------
_INVISIBLE = re.compile(r'[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f\u200b-\u200f\u2028\u2029\u2060\ufeff]')
_SPACES = re.compile(r'[ \t\u00a0\u2000-\u200a\u202f\u205f\u3000]+')
EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$')

LONG_TEXT = {'description', 'notes', 'comment', 'comments', 'instructions', 'problem_description', 'root_cause',
             'work_performed', 'parts_used', 'resolution', 'resolution_summary', 'closure_notes', 'general_notes',
             'symptoms', 'narrative', 'cause', 'solution', 'symptom', 'steps', 'release_steps', 'energy_sources',
             'required_ppe', 'legal_requirements', 'subcontract_details', 'initial_comment', 'release_notes',
             'cause_detail', 'environment', 'internal_conditions', 'model_justification', 'reason'}
# Valores que identifican algo que ya existe: se envían tal cual o dejarían de coincidir
NEVER = {'password', 'csrf_token', 'technical_data', 'phrase', 'confirm_username', 'next', 'json', 'payload',
         'value', 'values', 'target', 'old_value', 'lista', 'action', 'op_id', 'kinds', 'net_mode'}
CODE_FIELDS = {'code', 'serial_number', 'barcode', 'supplier_part_number', 'system_code', 'lock_numbers'}
EMAIL_FIELDS = {'email', 'alternative_email', 'to'}
PHONE_FIELDS = {'phone', 'mobile_phone'}
MONEY_FIELDS = {'equipment_cost', 'downtime_cost', 'unit_price', 'shipping_cost', 'cost', 'amount', 'rate'}
# Pantallas donde «code» NO es el código de un registro (códigos de confirmación, claves, etc.)
NO_CODE_FORMAT = ('config.', 'auth.', 'settings.', 'workflows.', 'qr.')


def clean_text(value, multiline=False):
    value = unicodedata.normalize('NFC', value or '')
    value = _INVISIBLE.sub('', value)
    if multiline:
        lines = [_SPACES.sub(' ', ln).rstrip() for ln in value.replace('\r\n', '\n').replace('\r', '\n').split('\n')]
        value = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines))
        return value.strip()
    return _SPACES.sub(' ', value.replace('\n', ' ').replace('\r', ' ')).strip()


def format_code(value):
    value = clean_text(value).upper()
    value = re.sub(r'\s*-\s*', '-', value)
    value = re.sub(r'\s+', '-', value)
    return re.sub(r'-{2,}', '-', value).strip('-')


def format_phone(value):
    value = clean_text(value)
    ext = ''
    m = re.search(r'\s*(?:ext\.?|extensi[oó]n|x)\s*(\d{1,6})\s*$', value, re.I)
    if m:
        ext, value = f' ext. {m.group(1)}', value[:m.start()]
    digits = re.sub(r'\D', '', value)
    plus = value.strip().startswith('+')
    if len(digits) == 10 and not plus:
        return f'{digits[:3]} {digits[3:6]} {digits[6:]}{ext}'
    if len(digits) == 12 and digits.startswith('52'):
        return f'+52 {digits[2:5]} {digits[5:8]} {digits[8:]}{ext}'
    return value.strip() + ext   # formato desconocido: no se inventa nada


def format_money(value):
    raw = clean_text(value)
    text = raw.replace('$', '').replace('MXN', '').replace('USD', '').replace(' ', '')
    if re.fullmatch(r'-?\d{1,3}(,\d{3})+(\.\d+)?', text):
        text = text.replace(',', '')
    return text if re.fullmatch(r'-?\d+(\.\d+)?', text) else raw


def capitalize_first(value):
    """Sólo si todo está en minúsculas: «motor principal» → «Motor principal». Mayúsculas (siglas) no se tocan."""
    letters = [c for c in value if c.isalpha()]
    if len(letters) >= 3 and all(c.islower() for c in letters):
        return value[0].upper() + value[1:]
    return value


@dataclass
class Change:
    field: str
    label: str
    before: str
    after: str
    visible: bool


def kind_of(name, endpoint):
    base = name.rsplit('_', 1)[0] if name.endswith(('_new', '_text')) else name
    if name in NEVER or 'password' in name or name.startswith(('csrf', 'p_', 'step_', 'date_')):
        return None
    if base in LONG_TEXT or name.endswith(('_notes', '_comment', '_description')):
        return 'long'
    if name in CODE_FIELDS and not (endpoint or '').startswith(NO_CODE_FORMAT):
        return 'code'
    if name in EMAIL_FIELDS or name.endswith('_email'):
        return 'email'
    if name in PHONE_FIELDS:
        return 'phone'
    if name in MONEY_FIELDS:
        return 'money'
    if name in ('name', 'title', 'full_name', 'display_name'):
        return 'title'
    return 'text'


def normalize_form(form, endpoint, labels=None):
    """Devuelve (nuevo_dict_de_listas, [Change]). ``form`` es un MultiDict."""
    from app.core import catalogs
    labels = labels or {}
    result, changes = {}, []
    for name in form.keys():
        values = form.getlist(name)
        kind = kind_of(name, endpoint)
        new_values = []
        for value in values:
            new = value
            if kind and isinstance(value, str):
                multiline = kind == 'long' or '\n' in value   # un texto de varios renglones conserva sus renglones
                if multiline:
                    new = clean_text(value, multiline=True)
                else:
                    new = clean_text(value)
                    if kind == 'code' and new:
                        new = format_code(new)
                    elif kind == 'email':
                        new = new.lower()
                    elif kind == 'phone' and new:
                        new = format_phone(new)
                    elif kind == 'money' and new:
                        new = format_money(new)
                    elif kind == 'title' and new:
                        new = capitalize_first(new)
                    if kind in ('text', 'title') and new:
                        new = catalogs.canonical(endpoint, name, new)
                    if new and (name == 'unit' or re.fullmatch(r'unit_\d+', name)):
                        from app.services.units import canonical as unit_canonical
                        new = unit_canonical(new)          # «PZAS», «piezas» -> «pza»
                if new != value:
                    visible = clean_text(value, multiline) != new
                    changes.append(Change(name, labels.get(name, name), value, new, visible))
            new_values.append(new)
        result[name] = new_values
    return result, changes


# ---------------------------------------------------------------------------
# Validaciones
# ---------------------------------------------------------------------------
@dataclass
class R:
    label: str
    required: bool = False
    maxlen: int = None
    kind: str = None           # int | number | date | email | url | phone
    min: float = None
    max: float = None
    unique: tuple = None       # (modelo 'paquete:Clase', columna, argumento de la URL con el id a excluir)
    not_before: str = None     # otro campo de fecha que no puede ser posterior
    gte: str = None            # otro campo numérico que no puede ser mayor
    lte: str = None
    when: tuple = None         # (campo, valor): sólo aplica si ese campo vale eso
    list_key: str = None       # sugerencias de una lista de valores
    hint: str = None


EQ_UNIQUE = ('app.models.equipment:Equipment', 'code', 'id')
SP_UNIQUE = ('app.blueprints.spare_parts.models:SparePart', 'code', 'id')
TOOL_UNIQUE = ('app.blueprints.tools.models:Tool', 'code', 'id')

_EQUIPMENT = {
    'name': R('Nombre del equipo', True, 100),
    'code': R('Código', False, 50, unique=EQ_UNIQUE, hint='Se genera con «Sugerir» si lo dejas vacío.'),
    'category': R('Categoría', True, 50, list_key='equipment_category'),
    'location': R('Ubicación', True, 100, list_key='location'),
    'plant_section': R('Sección o planta', True, 50, list_key='plant_section'),
    'manufacturer': R('Fabricante', False, 100, list_key='manufacturer'),
    'model': R('Modelo', False, 100),
    'serial_number': R('Número de serie', False, 100),
    'equipment_cost': R('Costo del equipo', kind='number', min=0, max=1e12),
    'downtime_cost': R('Costo de parada por hora', kind='number', min=0, max=1e10),
    'estimated_life_hours': R('Vida útil estimada', kind='number', min=0, max=2_000_000),
    'installation_date': R('Fecha de instalación', kind='date'),
    'commissioning_date': R('Puesta en marcha', kind='date', not_before='installation_date'),
    'warranty_until': R('Garantía hasta', kind='date'),
    'warranty_notes': R('Condiciones de la garantía', False, 200),
    'last_maintenance_date': R('Último mantenimiento mayor', kind='date'),
    'daily_operating_hours': R('Horas por día', kind='number', min=0, max=24, when=('operating_time_method', 'manual_fixed')),
    'operating_days_per_week': R('Días por semana', kind='int', min=0, max=7, when=('operating_time_method', 'manual_fixed')),
    'initial_counter_value': R('Valor inicial del contador', kind='number', min=0, when=('operating_time_method', 'counter_reading')),
    'last_counter_value': R('Última lectura', kind='number', min=0, gte='initial_counter_value',
                            when=('operating_time_method', 'counter_reading')),
}
_SPARE = {
    'code': R('Código', True, 50, unique=SP_UNIQUE),
    'name': R('Nombre', True, 200),
    'brand': R('Marca', False, 100, list_key='brand'),
    'model': R('Modelo', False, 100),
    'supplier': R('Proveedor', False, 200, list_key='supplier'),
    'category': R('Categoría', False, 50, list_key='spare_category'),
    'unit': R('Unidad', False, 20, list_key='unit'),
    'purchase_url': R('URL de compra', False, 500, kind='url'),
    'unit_price': R('Precio unitario', kind='number', min=0, max=1e10),
    'shipping_cost': R('Costo de envío', kind='number', min=0, max=1e10),
    'estimated_life_hours': R('Vida útil (horas)', kind='int', min=0, max=2_000_000),
    'estimated_life_years': R('Vida útil (años)', kind='number', min=0, max=100),
    'minimum_stock': R('Stock mínimo', kind='number', min=0),
    'reorder_point': R('Punto de pedido', kind='number', min=0, gte='minimum_stock'),
    'maximum_stock': R('Stock máximo', kind='number', min=0, gte='reorder_point'),
    'location_shelf': R('Ubicación', False, 50, list_key='shelf'),
}
_TOOL = {
    'code': R('Código', True, 50, unique=TOOL_UNIQUE),
    'name': R('Nombre', True, 150),
    'brand': R('Marca', False, 100, list_key='brand'),
    'model': R('Modelo', False, 100),
    'location': R('Ubicación', False, 150, list_key='tool_location'),
    'quantity': R('Cantidad', True, kind='int', min=1, max=100000),
    'calibration_due': R('Próxima calibración', kind='date'),
}
_PERIOD = {'date_from': R('Desde', kind='date'), 'date_to': R('Hasta', kind='date', not_before='date_from'),
           'from': R('Desde', kind='date'), 'to': R('Hasta', kind='date', not_before='from')}

RULES = {
    'equipment.create_equipment': _EQUIPMENT,
    'equipment.edit_equipment': _EQUIPMENT,
    'assets.location_save': {'code': R('Código de la ubicación', True, 40,
                                       unique=('app.blueprints.assets.models:AssetLocation', 'code', 'location_id')),
                             'name': R('Nombre de la ubicación', True, 150)},
    'equipment.add_reading': {'reading_value': R('Lectura del horómetro', True, kind='number', min=0, max=10_000_000)},
    'spare_parts.create': _SPARE,
    'spare_parts.edit': _SPARE,
    'spare_parts.add_movement': {'quantity': R('Cantidad', True, kind='number', min=0.0001, max=1e9),
                                 'warehouse': R('Almacén', False, 50, list_key='warehouse'),
                                 'reference_number': R('Referencia', False, 100)},
    'tools.create': _TOOL,
    'tools.edit': _TOOL,
    'incidents.create': {'title': R('Título', True, 200), 'location': R('Ubicación', False, 200, list_key='location')},
    'work_orders.create_order': {'problem_description': R('Descripción del problema', True, 5000),
                                 'temporary_location': R('Ubicación', False, 200, list_key='location')},
    'work_orders.complete_order': {'downtime_hours': R('Horas de paro', kind='number', min=0, max=10000),
                                   'work_performed': R('Trabajo realizado', True, 10000)},
    'work_orders.edit_order': {'downtime_hours': R('Horas de paro', kind='number', min=0, max=10000)},
    'preventive.group_create': {'name': R('Nombre de la gama', True, 200), 'freq_value': R('Cada cuánto', True, kind='int', min=1, max=1000, when=('freq_preset', 'custom')),
                                'tolerance_days': R('Días de margen', kind='int', min=0, max=365)},
    'preventive.group_edit': {'name': R('Nombre de la gama', True, 200), 'freq_value': R('Cada cuánto', True, kind='int', min=1, max=1000, when=('freq_preset', 'custom')),
                              'tolerance_days': R('Días de margen', kind='int', min=0, max=365)},
    'preventive.catalog_create': {'name': R('Nombre', True, 150), 'estimated_duration_min': R('Duración', kind='int', min=0, max=100000)},
    'preventive.catalog_edit': {'name': R('Nombre', True, 150), 'estimated_duration_min': R('Duración', kind='int', min=0, max=100000)},
    'external_services.create': {'title': R('Título', True, 200), 'provider_name': R('Proveedor', False, 200, list_key='supplier'),
                                 'cost': R('Costo', kind='number', min=0), 'start_date': R('Inicio', kind='date'),
                                 'end_date': R('Fin', kind='date', not_before='start_date')},
    'external_services.edit_service': {'title': R('Título', True, 200), 'provider_name': R('Proveedor', False, 200, list_key='supplier'),
                                       'cost': R('Costo', kind='number', min=0), 'start_date': R('Inicio', kind='date'),
                                       'end_date': R('Fin', kind='date', not_before='start_date')},
    'safety.procedure_create': {'code': R('Código', True, 50), 'name': R('Nombre', True, 200)},
    'safety.procedure_edit': {'code': R('Código', True, 50), 'name': R('Nombre', True, 200)},
    'documents.create': {'title': R('Título', True, 200)},
    'equipment.system_save': {'code': R('Código del sistema', True, 20,
                                        unique=('app.models.system:System', 'code', 'system_id')),
                              'name': R('Nombre del sistema', True, 100)},
    'admin.edit_user': {'alternative_email': R('Correo alternativo', False, 120, kind='email'),
                        'mobile_phone': R('Teléfono móvil', False, 20), 'phone': R('Teléfono', False, 20),
                        'hire_date': R('Fecha de ingreso', kind='date'), 'birth_date': R('Fecha de nacimiento', kind='date')},
    'admin.profile': {'mobile_phone': R('Teléfono móvil', False, 20), 'phone': R('Teléfono', False, 20)},
    'informes.export_xlsx': _PERIOD,
}


def _model(path):
    import importlib
    module, cls = path.split(':')
    return getattr(importlib.import_module(module), cls)


def _number(value, integer=False):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if integer and not number.is_integer():
        return None
    return number


def _is_edit(endpoint):
    return 'edit' in (endpoint or '').split('.')[-1]


def validate(endpoint, form, view_args=None):
    """Lista de mensajes de error (vacía = todo bien)."""
    from datetime import date
    rules = RULES.get(endpoint) or {}
    errors = []
    get = lambda name: (form.get(name) or '').strip() if isinstance(form.get(name), str) else form.get(name)  # noqa: E731
    for name, r in rules.items():
        if r.when and get(r.when[0]) != r.when[1]:
            continue
        if name not in form and not r.required:
            continue
        value = get(name)
        if not value:
            if r.required and (name in form or not _is_edit(endpoint)):
                errors.append(f'«{r.label}» es obligatorio.')
            continue
        if r.maxlen and len(value) > r.maxlen:
            errors.append(f'«{r.label}» admite hasta {r.maxlen} caracteres (tiene {len(value)}).')
        if r.kind in ('int', 'number'):
            number = _number(value, r.kind == 'int')
            if number is None:
                errors.append(f'«{r.label}» debe ser un número{" entero" if r.kind == "int" else ""}.')
                continue
            if r.min is not None and number < r.min:
                errors.append(f'«{r.label}» no puede ser menor que {r.min:g}.')
            if r.max is not None and number > r.max:
                errors.append(f'«{r.label}» no puede ser mayor que {r.max:g}.')
            for other, op in ((r.gte, 'gte'), (r.lte, 'lte')):
                if other and _number(get(other)) is not None:
                    o = _number(get(other))
                    if op == 'gte' and number < o:
                        errors.append(f'«{r.label}» no puede ser menor que «{rules[other].label}».')
                    if op == 'lte' and number > o:
                        errors.append(f'«{r.label}» no puede ser mayor que «{rules[other].label}».')
        elif r.kind == 'date':
            try:
                day = date.fromisoformat(value[:10])
            except ValueError:
                errors.append(f'«{r.label}» no es una fecha válida.')
                continue
            if not 1900 <= day.year <= 2200:
                errors.append(f'«{r.label}»: revisa el año ({day.year}).')
            if r.not_before and get(r.not_before):
                try:
                    if day < date.fromisoformat(get(r.not_before)[:10]):
                        errors.append(f'«{r.label}» no puede ser anterior a «{rules[r.not_before].label}».')
                except ValueError:
                    pass
        elif r.kind == 'email' and not EMAIL_RE.match(value):
            errors.append(f'«{r.label}» no parece un correo válido.')
        elif r.kind == 'url' and not re.match(r'^https?://[^\s]+\.[^\s]+', value):
            errors.append(f'«{r.label}» debe empezar con http:// o https://')
        if r.unique:
            model = _model(r.unique[0])
            column = getattr(model, r.unique[1])
            from sqlalchemy import func
            query = model.query.filter(func.lower(column) == value.lower())
            exclude = (view_args or {}).get(r.unique[2]) or _number(form.get(r.unique[2]), True)
            if exclude:
                query = query.filter(model.id != int(exclude))
            if query.first():
                errors.append(f'Ya existe un registro con {r.label.lower()} «{value}».')
    return errors


def client_rules(endpoint):
    """Reglas para el navegador (mismas que las del servidor)."""
    from app.core import catalogs
    rules = RULES.get(endpoint) or {}
    out = {}
    for name, r in rules.items():
        item = {k: v for k, v in {'label': r.label, 'required': r.required, 'maxlen': r.maxlen, 'kind': r.kind,
                                  'min': r.min, 'max': r.max, 'notBefore': r.not_before, 'gte': r.gte, 'lte': r.lte,
                                  'when': list(r.when) if r.when else None, 'hint': r.hint}.items() if v not in (None, False)}
        if r.unique:
            item['unique'] = endpoint
        if r.list_key:
            item['options'] = catalogs.suggestions(r.list_key)
        out[name] = item
    kinds = {}
    return {'fields': out, 'kinds': kinds, 'noCode': (endpoint or '').startswith(NO_CODE_FORMAT)}


# ---------------------------------------------------------------------------
# Integración con Flask
# ---------------------------------------------------------------------------
_STASH = {}
# A dónde regresar si el formulario no tiene pantalla propia (sólo recibe el envío)
BACK = {'equipment.system_save': 'equipment.systems', 'assets.location_save': 'assets.hierarchy'}


def _stash(data):
    import secrets
    import time
    now = time.time()
    for key in [k for k, (t, _) in _STASH.items() if now - t > 900]:
        _STASH.pop(key, None)
    token = secrets.token_urlsafe(12)
    _STASH[token] = (now, data)
    return token


def install(app):
    from flask import flash, g, jsonify, redirect, request, session
    from flask_login import current_user
    from werkzeug.datastructures import ImmutableMultiDict

    @app.before_request
    def _quality():
        if request.method != 'POST' or not request.endpoint or request.is_json:
            return None
        if request.endpoint in ('auth.login', 'static') or not request.form:
            return None
        labels = {n: r.label for n, r in (RULES.get(request.endpoint) or {}).items()}
        try:
            cleaned, changes = normalize_form(request.form, request.endpoint, labels)
        except Exception:  # nunca impedir un guardado por el formateo
            app.logger.exception('Formato de captura')
            return None
        if changes:
            request.__dict__['form'] = ImmutableMultiDict([(k, v) for k, vs in cleaned.items() for v in vs])
            g.format_changes = [c for c in changes if c.visible]
        errors = validate(request.endpoint, request.form, request.view_args)
        if errors:
            data = {k: v for k, v in request.form.items(multi=True)
                    if 'password' not in k and k not in ('csrf_token',) and len(str(v)) < 20000}
            session['_sami_restore'] = _stash(data)
            for err in errors[:8]:
                flash(err, 'danger')
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify(success=False, ok=False, errors=errors), 422
            from flask import url_for
            if 'GET' in (request.url_rule.methods or ()):
                return redirect(request.url)
            return redirect(request.referrer or url_for(BACK.get(request.endpoint, 'dashboard.index')))
        return None

    @app.after_request
    def _report_format(response):
        changes = getattr(g, 'format_changes', None)
        if changes and response.status_code in (200, 302, 303) and current_user.is_authenticated:
            text = '; '.join(f'{c.label}: «{c.before.strip()[:40]}» → «{c.after[:40]}»' for c in changes[:4])
            try:
                flash(f'Se ajustó el formato. {text}', 'info')
                from app.core.models import AuditLog
                from app import db
                db.session.add(AuditLog(user_id=current_user.id, username=current_user.username, category='formato',
                                        action=f'Formato ajustado en {request.endpoint}',
                                        details='\n'.join(f'{c.field}: {c.before!r} → {c.after!r}' for c in changes)[:4000],
                                        ip_address=(request.remote_addr or '')[:64]))
                db.session.commit()
            except Exception:
                app.logger.exception('Bitácora de formato')
        return response

    @app.context_processor
    def _quality_context():
        endpoint = request.endpoint if request else None
        restore = None
        token = session.pop('_sami_restore', None) if request and request.method == 'GET' and '_sami_restore' in session else None
        if token and token in _STASH:
            restore = _STASH.pop(token)[1]
        try:
            rules = client_rules(endpoint) if endpoint in RULES else None
        except Exception:
            rules = None
        return {'form_rules': rules, 'form_restore': restore}

    @app.route('/api/unique-check')
    def unique_check():
        if not current_user.is_authenticated:
            return jsonify(ok=False), 401
        endpoint, name, value = request.args.get('endpoint'), request.args.get('field'), (request.args.get('value') or '').strip()
        rule = (RULES.get(endpoint) or {}).get(name)
        if not rule or not rule.unique or not value:
            return jsonify(ok=True, taken=False)
        model = _model(rule.unique[0])
        from sqlalchemy import func
        query = model.query.filter(func.lower(getattr(model, rule.unique[1])) == value.lower())
        if request.args.get('exclude', type=int):
            query = query.filter(model.id != request.args.get('exclude', type=int))
        return jsonify(ok=True, taken=query.first() is not None)
