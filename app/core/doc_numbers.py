"""Folio automático de los documentos que no se capturan con formulario de código (v2.20).

Paros de línea (PL-), bloqueos de seguridad (BLQ-), reservas de material (RES-), movimientos de almacén (MOV-) y
análisis de falla (ACF-) reciben su folio al guardarse, sin importar desde qué pantalla o proceso se crean.
Así todo documento ligado a un mantenimiento se puede citar y buscar por su código.

``backfill()`` pone folio a los registros que ya existían (sólo llena el campo vacío; nunca cambia uno asignado)
y liga las entradas de almacén con la orden de compra cuyo folio llevan como referencia.
"""
import re
from datetime import datetime

from sqlalchemy import event
from sqlalchemy.orm import Session

from app import db
from app.core.record_codes import AUTO_NUMBERED, SPECS

_classes = None


def _class_map():
    global _classes
    if _classes is None:
        found = {}
        for kind in AUTO_NUMBERED:
            try:
                found[SPECS[kind].cls] = kind
            except Exception:   # noqa: BLE001 - módulo opcional sin cargar
                continue
        _classes = found
    return _classes


def _prefix(kind, when=None):
    """``PL-2026-``; con ``when`` usa el año del documento (folios de registros anteriores)."""
    prefix = SPECS[kind].prefix({})
    return prefix.replace(f'-{datetime.now().year}-', f'-{when.year}-', 1) if when else prefix


def _biggest(session, kind, prefix):
    spec = SPECS[kind]
    column = spec.column()
    pattern = re.compile(rf'^{re.escape(prefix)}(\d+)$', re.IGNORECASE)
    biggest = 0
    for (value,) in session.query(column).filter(column.ilike(f'{prefix}%')):
        m = pattern.match((value or '').strip())
        if m:
            biggest = max(biggest, int(m.group(1)))
    return biggest


def _fmt(kind, prefix, n):
    return f'{prefix}{n:0{SPECS[kind].width}d}'


def _link_purchase(session, movement):
    """Entrada de almacén cuyo folio de referencia es el de una orden de compra -> se liga a esa OC."""
    if movement.purchase_order_id or movement.movement_type != 'in' or not movement.reference_number:
        return
    from app.models.purchasing import PurchaseOrder
    po = session.query(PurchaseOrder.id).filter(PurchaseOrder.number == movement.reference_number.strip()).first()
    if po:
        movement.purchase_order_id = po[0]


@event.listens_for(Session, 'before_flush')
def _assign_numbers(session, _ctx, _instances):
    classes = _class_map()
    pending = {}
    for obj in list(session.new):
        kind = classes.get(type(obj))
        if kind and not getattr(obj, 'number', None):
            pending.setdefault(kind, []).append(obj)
    if not pending:
        return
    with session.no_autoflush:
        for kind, objs in pending.items():
            prefix = _prefix(kind)
            n = _biggest(session, kind, prefix)
            for obj in objs:
                n += 1
                obj.number = _fmt(kind, prefix, n)
                if kind == 'movement':
                    _link_purchase(session, obj)


def backfill(make_backup=True):
    """Folio para los registros anteriores a 2.20 (por año de su fecha, en orden de captura). Idempotente."""
    from sqlalchemy import inspect
    tables = set(inspect(db.engine).get_table_names())
    todo = []
    for kind in AUTO_NUMBERED:
        spec = SPECS[kind]
        try:
            cls = spec.cls
        except Exception:   # noqa: BLE001
            continue
        if cls.__tablename__ not in tables:
            continue
        if db.session.query(cls.id).filter(spec.column().is_(None)).first():
            todo.append(kind)
    if not todo:
        return {}
    if make_backup:
        try:
            from app.core.backup import create_backup
            create_backup(kind='actualizacion', include_files=False,
                          notes='Antes de asignar folio a paros, bloqueos, reservas, movimientos y análisis (2.20)')
        except Exception:   # noqa: BLE001 - sin respaldo no se toca nada
            return {'error': 'no se pudo respaldar'}
    done = {}
    with db.session.no_autoflush:
        for kind in todo:
            spec = SPECS[kind]
            cls, column, date_attr = spec.cls, spec.column(), AUTO_NUMBERED[kind]
            counters = {}
            rows = db.session.query(cls).filter(column.is_(None)).order_by(cls.id).all()
            for row in rows:
                when = getattr(row, date_attr, None) or datetime.now()
                prefix = _prefix(kind, when)
                if prefix not in counters:
                    counters[prefix] = _biggest(db.session, kind, prefix)
                counters[prefix] += 1
                row.number = _fmt(kind, prefix, counters[prefix])
                if kind == 'movement':
                    _link_purchase(db.session, row)
            done[kind] = len(rows)
    db.session.commit()
    return done

