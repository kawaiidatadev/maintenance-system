"""Código único de cada registro.

Todo registro nace con un código que SAMI genera solo (el siguiente libre de su serie) y que no se repite.
Quien registra puede seguir sin tocarlo o pulsar «Escribir mi código» y poner uno propio; SAMI revisa en
vivo y al guardar que nadie más lo use (sin distinguir mayúsculas).

Uso en una vista::

    code, error = take('tool', request.form, tool)     # antes de llenar el registro con el formulario
    ...
    if error: flash(error, 'danger') ...
    tool.code = code

Para folios con alta concurrencia (OT, incidencias, órdenes de compra) usa ``insert`` en lugar de ``take``:
reintenta con el siguiente folio si otra PC tomó el mismo al mismo tiempo.

El formulario manda ``<campo>_mode``: ``auto`` (el generado), ``manual`` (lo escribió la persona) o
``keep`` (al editar, conservar el actual). Sin ese dato se entiende que lo escrito es manual.
"""
import re
from dataclasses import dataclass
from datetime import datetime
from importlib import import_module

from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required
from sqlalchemy import func

from app import db


class CodeError(ValueError):
    pass


@dataclass(frozen=True)
class Spec:
    kind: str
    label: str              # «la herramienta»
    model: str              # 'paquete.modulo:Clase'
    module: str             # módulo de permisos que debe poder ver
    field: str = 'code'
    maxlen: int = 50
    prefix: object = None   # texto fijo o función(ctx) -> texto
    width: int = 4
    deps: tuple = ()        # campos del formulario que cambian el código sugerido
    name_attr: str = 'name'

    @property
    def cls(self):
        mod, _, name = self.model.partition(':')
        return getattr(import_module(mod), name)

    def column(self):
        return getattr(self.cls, self.field)


def _year(p):
    return lambda ctx: f'{p}-{datetime.now().year}-'


def _spare_prefix(ctx):
    return 'CON' if (ctx.get('item_type') or 'spare').strip().lower() not in ('spare', '') else 'REF'


_LEVEL_PREFIX = {'planta': 'PLT-', 'edificio': 'EDF-', 'area': 'ARE-', 'linea': 'LIN-', 'zona': 'ZON-'}


def _location_prefix(ctx):
    return _LEVEL_PREFIX.get((ctx.get('level') or 'area').strip().lower(), 'UB-')


_EQUIPMENT_TYPES = {'BOMBA': 'BOM', 'MOTOR': 'MOT', 'COMPRESOR': 'COM', 'VALVULA': 'VAL', 'VÁLVULA': 'VAL',
                    'TANQUE': 'TAN', 'CINTA': 'CIN', 'VENTILADOR': 'VEN', 'REDUCTOR': 'RED', 'SENSOR': 'SEN',
                    'SECADOR': 'SEC', 'FILTRO': 'FIL', 'PISTOLA': 'PIS', 'TUBERIA': 'TUB', 'TUBERÍA': 'TUB',
                    'SISTEMA': 'SIS'}


def _short(text, n):
    import unicodedata
    clean = unicodedata.normalize('NFKD', str(text or '')).encode('ascii', 'ignore').decode().upper()
    return re.sub(r'[^A-Z0-9]', '', clean)[:n]


def equipment_prefix(ctx):
    """Tipo-ubicación-sección (``BOM-L1-SMT-``); sólo usa lo que ya se capturó."""
    cat = (ctx.get('category') or '').strip()
    parts = [_EQUIPMENT_TYPES.get(cat.upper()) or _short(cat, 3) or 'EQ']
    for key in ('location', 'plant_section'):
        piece = _short(ctx.get(key), 4)
        if piece:
            parts.append(piece)
    return '-'.join(parts) + '-'


SPECS = {s.kind: s for s in (
    Spec('equipment', 'el equipo', 'app.models.equipment:Equipment', 'equipment', prefix=equipment_prefix, width=3,
         deps=('category', 'location', 'plant_section')),
    Spec('spare_part', 'la refacción', 'app.blueprints.spare_parts.models:SparePart', 'spare_parts',
         prefix=_spare_prefix, deps=('item_type',)),
    Spec('tool', 'la herramienta', 'app.blueprints.tools.models:Tool', 'tools', prefix='HER-'),
    Spec('kit', 'el kit', 'app.models.purchasing:SparePartKit', 'spare_parts', maxlen=40, prefix='KIT-', width=3),
    Spec('ppe', 'el artículo de EPP', 'app.models.ppe:PPEItem', 'ppe', maxlen=40, prefix='EPP-', width=3),
    Spec('course', 'el curso', 'app.models.training:Course', 'training', maxlen=30, prefix='CAP-', width=3),
    Spec('supplier', 'el proveedor', 'app.models.supplier:Supplier', 'purchasing', maxlen=30, prefix='PRV-'),
    Spec('document', 'el documento', 'app.blueprints.documents.models:Document', 'documents', maxlen=60,
         prefix='DOC-', name_attr='title'),
    Spec('procedure', 'el procedimiento', 'app.blueprints.safety.models:SafetyProcedure', 'safety', prefix='SEG-',
         width=3),
    Spec('system', 'el sistema', 'app.models.system:System', 'equipment', maxlen=20, prefix='SIS-', width=3),
    Spec('location', 'la ubicación', 'app.blueprints.assets.models:AssetLocation', 'equipment', maxlen=40,
         prefix=_location_prefix, width=3, deps=('level',)),
    Spec('work_order', 'la orden de trabajo', 'app.models.work_order:WorkOrder', 'work_orders', field='number',
         maxlen=20, prefix=_year('OT'), name_attr='problem_description'),
    Spec('incident', 'la incidencia', 'app.blueprints.incidents.models:Incident', 'incidents', field='number',
         maxlen=20, prefix=_year('INC'), name_attr='title'),
    Spec('purchase_order', 'la orden de compra', 'app.models.purchasing:PurchaseOrder', 'purchasing',
         field='number', maxlen=30, prefix=_year('OC'), name_attr=''),
    Spec('external_service', 'el servicio externo', 'app.blueprints.external_services.models:ExternalService',
         'external_services', maxlen=20, prefix=_year('SX'), name_attr='title'),
    # Documentos que SAMI numera solo al crearlos (v2.20, app.core.doc_numbers): no tienen campo en pantalla
    Spec('line_stop', 'el paro de línea', 'app.blueprints.line_stops.models:LineStop', 'line_stops', field='number',
         maxlen=20, prefix=_year('PL'), name_attr='area'),
    Spec('lockout', 'el bloqueo de seguridad', 'app.blueprints.safety.models:SafetyLockout', 'safety',
         field='number', maxlen=20, prefix=_year('BLQ'), name_attr='lock_numbers'),
    Spec('reservation', 'la reserva de material', 'app.blueprints.spare_parts.reservations:MaterialReservation',
         'spare_parts', field='number', maxlen=20, prefix=_year('RES'), name_attr='note'),
    Spec('movement', 'el movimiento de almacén', 'app.blueprints.spare_parts.models:SparePartMovement',
         'spare_parts', field='number', maxlen=20, prefix=_year('MOV'), width=5, name_attr='description'),
    Spec('failure_analysis', 'el análisis de falla', 'app.blueprints.metodo.models:FailureAnalysis', 'metodo',
         field='number', maxlen=20, prefix=_year('ACF'), name_attr='trigger_reason'),
)}

# Documentos con folio que asigna SAMI al guardarlos (sin «Escribir mi código»): tipo -> campo de fecha
AUTO_NUMBERED = {'line_stop': 'started_at', 'lockout': 'applied_at', 'reservation': 'created_at',
                 'movement': 'created_at', 'failure_analysis': 'created_at'}


# ---------------------------------------------------------------------------------------------------------
# Generar y revisar
# ---------------------------------------------------------------------------------------------------------
def next_in_series(model, column, prefix, width=4):
    """Siguiente código libre ``prefix`` + número: toma el mayor número ya usado (ignora los códigos escritos
    a mano que no siguen la serie) y salta los que estén ocupados."""
    pattern = re.compile(rf'^{re.escape(prefix)}(\d+)$', re.IGNORECASE)
    biggest = 0
    for (value,) in db.session.query(column).filter(column.ilike(f'{prefix}%')):
        m = pattern.match((value or '').strip())
        if m:
            biggest = max(biggest, int(m.group(1)))
    n = biggest + 1
    while True:
        code = f'{prefix}{n:0{width}d}'
        if not db.session.query(model).filter(func.lower(column) == code.lower()).first():
            return code
        n += 1


def next_code(kind, **ctx):
    spec = SPECS[kind]
    prefix = spec.prefix(ctx) if callable(spec.prefix) else (spec.prefix or '')
    return next_in_series(spec.cls, spec.column(), prefix, spec.width)


def clean(kind, value):
    """Mismo formato que aplica la captura (mayúsculas, guiones en lugar de espacios)."""
    from app.core.data_quality import format_code
    return format_code(str(value or ''))


def holder(kind, code, exclude_id=None):
    """El registro que ya usa ``code`` (sin distinguir mayúsculas) o None."""
    spec = SPECS[kind]
    if not code:
        return None
    q = db.session.query(spec.cls).filter(func.lower(spec.column()) == code.strip().lower())
    if exclude_id:
        q = q.filter(spec.cls.id != int(exclude_id))
    return q.first()


def describe(kind, record):
    spec = SPECS[kind]
    name = ' '.join(str(getattr(record, spec.name_attr, None) or '').split()) if spec.name_attr else ''
    return f'{spec.label} «{name[:60]}»' if name else f'{spec.label} #{record.id}'


def check(kind, code, exclude_id=None):
    """(ok, mensaje) para mostrar junto al campo."""
    spec = SPECS[kind]
    code = clean(kind, code)
    if not code:
        return False, 'Escribe un código o vuelve al automático.'
    if len(code) > spec.maxlen:
        return False, f'Máximo {spec.maxlen} caracteres.'
    other = holder(kind, code, exclude_id)
    if other is not None:
        return False, f'Ya existe un registro con el código {code}: lo usa {describe(kind, other)}. Escribe otro.'
    return True, f'{code} está libre.'


def take(kind, form, record=None, name=None, ctx=None):
    """Código a guardar según lo que mandó el formulario: ``(código, error)``."""
    spec = SPECS[kind]
    name = name or spec.field
    record_id = getattr(record, 'id', None) if record is not None else None
    current = getattr(record, spec.field, None) if record_id else None
    typed = clean(kind, form.get(name))
    mode = (form.get(f'{name}_mode') or '').strip().lower()
    if mode not in ('auto', 'manual', 'keep'):
        mode = 'manual' if typed and typed != (current or '') else ('keep' if current else 'auto')
    if mode in ('keep', 'auto') and current:   # el automático sólo aplica a registros nuevos
        return current, None
    if mode == 'manual':
        if current and typed == current:
            return current, None
        ok, message = check(kind, typed, record_id)
        return (typed, None) if ok else (None, message)
    # Automático: se respeta el que vio la persona si sigue libre; si otra PC lo tomó, el siguiente.
    if typed and len(typed) <= spec.maxlen and holder(kind, typed, record_id) is None:
        return typed, None
    ctx = dict(ctx or {})
    for dep in spec.deps:
        ctx.setdefault(dep, form.get(dep))
    return next_code(kind, **ctx), None


def insert(obj, kind, form, ctx=None, commit=False, name=None):
    """Inserta ``obj`` con su folio. Automático: reintenta con el siguiente si dos PCs chocan.
    Escrito a mano: si alguien lo tomó un instante antes, avisa en lugar de cambiarlo."""
    from sqlalchemy.exc import IntegrityError

    from app.services.folios import insert_with_folio
    spec = SPECS[kind]
    code, error = take(kind, form, obj, name=name, ctx=ctx)
    if error:
        raise CodeError(error)
    manual = (form.get(f'{name or spec.field}_mode') or '').lower() == 'manual' or (
        not form.get(f'{name or spec.field}_mode') and clean(kind, form.get(name or spec.field)))
    if manual:
        setattr(obj, spec.field, code)
        db.session.add(obj)
        try:
            db.session.commit() if commit else db.session.flush()
        except IntegrityError as exc:
            db.session.rollback()
            raise CodeError(f'El código {code} lo acaba de tomar otro registro. Escribe otro.') from exc
        return obj
    first = [code]

    def generator():
        return first.pop() if first else next_code(kind, **(ctx or {}))
    return insert_with_folio(obj, spec.field, generator, commit=commit)


# ---------------------------------------------------------------------------------------------------------
# Rutas para el campo del formulario (sugerencia en vivo y revisión de duplicados)
# ---------------------------------------------------------------------------------------------------------
codes_bp = Blueprint('codigos', __name__, url_prefix='/codigos')


def _allowed(kind):
    from app.core.access import can
    spec = SPECS.get(kind)
    return spec is not None and can(current_user, spec.module, 'ver')


@codes_bp.route('/<kind>/siguiente')
@login_required
def siguiente(kind):
    if not _allowed(kind):
        return jsonify({'ok': False, 'message': 'No tienes permiso.'}), 403
    ctx = {k: request.args.get(k) for k in SPECS[kind].deps}
    return jsonify({'ok': True, 'code': next_code(kind, **ctx)})


@codes_bp.route('/<kind>/revisar')
@login_required
def revisar(kind):
    if not _allowed(kind):
        return jsonify({'ok': False, 'message': 'No tienes permiso.'}), 403
    ok, message = check(kind, request.args.get('code'), request.args.get('excluir', type=int))
    return jsonify({'ok': ok, 'message': message})


def install(app):
    app.register_blueprint(codes_bp)

    def next_record_code(kind, **ctx):
        try:
            return next_code(kind, **ctx)
        except Exception:   # nunca romper el formulario por la sugerencia
            app.logger.exception('No se pudo generar el código de %s', kind)
            return ''
    app.jinja_env.globals.update(next_record_code=next_record_code, code_spec=SPECS.get)
