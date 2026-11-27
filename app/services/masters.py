"""Datos maestros consistentes: proveedores, modos de falla, ubicaciones, conteo físico y kits.

Regla general (como en un ERP): un maestro con movimientos no se borra, se inactiva; los textos libres antiguos se
conservan y se ligan al maestro sin perderlos.
"""
import re
import unicodedata
from datetime import date, datetime

from app import db

# Modos de falla genéricos para clasificar los correctivos (el usuario puede agregar más con «+» o en Listas de valores)
DEFAULT_FAILURE_MODES = ('Fuga', 'Vibración anormal', 'Ruido anormal', 'Sobrecalentamiento', 'No arranca', 'Paro inesperado',
                         'Desgaste', 'Rotura o fractura', 'Falla eléctrica', 'Falla de control o sensor', 'Desajuste o desalineación',
                         'Obstrucción o atasco', 'Corrosión', 'Baja presión o caudal', 'Error de operación')
TASK_SOURCES = (('fabricante', 'Instrucciones del fabricante'), ('protocolo', 'Protocolo genérico del tipo de equipo'),
                ('rcm', 'Análisis RCM / modos de falla'), ('experiencia', 'Experiencia y fallas pasadas'), ('legal', 'Requisito legal o normativo'))
TASK_SOURCE_LABELS = dict(TASK_SOURCES)


def fold(text):
    text = unicodedata.normalize('NFKD', str(text or '')).encode('ascii', 'ignore').decode().lower()
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', text).split())


# ---------------------------------------------------------------------------------------------------------
# Proveedores
# ---------------------------------------------------------------------------------------------------------
def next_supplier_code():
    from app.models.supplier import Supplier
    nums = [int(m.group(1)) for (c,) in db.session.query(Supplier.code) for m in [re.match(r'PRV-(\d+)$', c or '')] if m]
    return f'PRV-{(max(nums) + 1) if nums else 1:04d}'


def find_supplier(name):
    from app.models.supplier import Supplier
    key = fold(name)
    if not key:
        return None
    for s in Supplier.query.all():
        if fold(s.name) == key or (s.code and fold(s.code) == key):
            return s
    return None


def link_supplier_texts(user=None):
    """Crea proveedores a partir de los textos libres de refacciones, servicios externos y la lista de valores, y los
    liga. No borra los textos. Respalda antes. Devuelve (creados, ligados)."""
    from app.blueprints.external_services.models import ExternalService
    from app.blueprints.spare_parts.models import SparePart
    from app.core.catalogs import CatalogValue
    from app.models.supplier import Supplier
    try:
        from app.core.backup import create_backup
        create_backup('pre-proveedores', user, include_files=False, notes='Antes de ligar proveedores a los textos')
    except Exception:   # noqa: BLE001
        pass
    names = {}
    for (t,) in db.session.query(SparePart.supplier).filter(SparePart.supplier.isnot(None)):
        names.setdefault(fold(t), t.strip())
    for (t,) in db.session.query(ExternalService.provider_name).filter(ExternalService.provider_name.isnot(None)):
        names.setdefault(fold(t), t.strip())
    for (t,) in db.session.query(CatalogValue.value).filter(CatalogValue.list_key == 'supplier'):
        names.setdefault(fold(t), t.strip())
    created = linked = 0
    for key, name in names.items():
        if not key:
            continue
        if not find_supplier(name):
            db.session.add(Supplier(code=next_supplier_code(), name=name[:200]))
            db.session.flush()
            created += 1
    for p in SparePart.query.filter(SparePart.supplier.isnot(None), SparePart.supplier_id.is_(None)):
        s = find_supplier(p.supplier)
        if s:
            p.supplier_id = s.id
            linked += 1
    for x in ExternalService.query.filter(ExternalService.provider_name.isnot(None), ExternalService.supplier_id.is_(None)):
        s = find_supplier(x.provider_name)
        if s:
            x.supplier_id = s.id
            linked += 1
    db.session.commit()
    return created, linked


def _autolink(session, flush_context, instances):
    """Al guardar una refacción o un servicio con el proveedor escrito, se liga al maestro si coincide el nombre."""
    from app.blueprints.external_services.models import ExternalService
    from app.blueprints.spare_parts.models import SparePart
    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, SparePart) and obj.supplier and not obj.supplier_id:
            text = obj.supplier
        elif isinstance(obj, ExternalService) and obj.provider_name and not obj.supplier_id:
            text = obj.provider_name
        else:
            continue
        try:
            with session.no_autoflush:
                s = find_supplier(text)
        except Exception:   # noqa: BLE001 - tabla aún no creada
            continue
        if s:
            obj.supplier_id = s.id


def install():
    from sqlalchemy import event
    if not event.contains(db.session.__class__, 'before_flush', _autolink):
        event.listen(db.session.__class__, 'before_flush', _autolink)


# ---------------------------------------------------------------------------------------------------------
# Modos de falla (lista de valores ligada a la OT)
# ---------------------------------------------------------------------------------------------------------
def seed_failure_modes():
    from app.core.catalogs import CatalogValue
    have = {fold(v) for (v,) in db.session.query(CatalogValue.value).filter_by(list_key='failure_mode')}
    added = 0
    for name in DEFAULT_FAILURE_MODES:
        if fold(name) not in have:
            db.session.add(CatalogValue(list_key='failure_mode', value=name))
            added += 1
    if added:
        db.session.commit()
    return added


def failure_modes():
    from app.core.catalogs import CatalogValue
    return CatalogValue.query.filter_by(list_key='failure_mode', is_active=True).order_by(CatalogValue.value).all()


def failure_mode_name(mode_id):
    from app.core.catalogs import CatalogValue
    v = db.session.get(CatalogValue, mode_id) if mode_id else None
    return v.value if v else None


# ---------------------------------------------------------------------------------------------------------
# Conteo físico de inventario
# ---------------------------------------------------------------------------------------------------------
def count_rows(warehouse):
    from app.blueprints.spare_parts.models import InventoryStock, SparePart
    rows = (InventoryStock.query.join(SparePart, SparePart.id == InventoryStock.spare_part_id)
            .filter(InventoryStock.warehouse == warehouse, SparePart.is_active.is_(True)).order_by(SparePart.code).all())
    return rows


def apply_count(warehouse, counted, user_id, note=None):
    """counted = {spare_part_id: cantidad contada}. Genera un ajuste (entrada o salida) por cada diferencia."""
    from app.blueprints.spare_parts.models import InventoryStock
    from app.blueprints.spare_parts.services import register_movement
    ref = f'Conteo físico {date.today():%d/%m/%Y}'
    diffs = []
    for part_id, qty in counted.items():
        stock = InventoryStock.query.filter_by(spare_part_id=part_id, warehouse=warehouse).first()
        current = float(stock.current_stock or 0) if stock else 0.0
        diff = round(qty - current, 4)
        if abs(diff) < 1e-9:
            continue
        ok = register_movement(spare_part_id=part_id, quantity=abs(diff), movement_type='in' if diff > 0 else 'out', warehouse=warehouse,
                               reference=ref, description=f'Ajuste por conteo: sistema {current:g}, contado {qty:g}' + (f' · {note}' if note else ''),
                               performed_by_id=user_id)
        if ok:
            diffs.append((part_id, current, qty, diff))
    db.session.commit()
    return diffs


# ---------------------------------------------------------------------------------------------------------
# Kits
# ---------------------------------------------------------------------------------------------------------
def reserve_kit(kit, order, user_id):
    from app.blueprints.spare_parts.reservations import MaterialReservation, available
    short = []
    for item in kit.items:
        qty = float(item.quantity or 0)
        if qty <= 0:
            continue
        db.session.add(MaterialReservation(spare_part_id=item.spare_part_id, work_order_id=order.id, quantity=qty,
                                           note=f'Kit {kit.code}', created_by_id=user_id))
        if available(item.spare_part_id) < qty:
            short.append(item.spare_part.code if item.spare_part else str(item.spare_part_id))
    db.session.commit()
    return short
