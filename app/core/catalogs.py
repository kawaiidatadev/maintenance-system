"""Listas de valores: los textos que se repiten (fabricantes, marcas, proveedores, ubicaciones…).

Se forman con lo que ya está capturado más lo que el administrador agrega. Desde Administrar › Listas de valores
se pueden agregar, corregir la escritura (y, si se pide, aplicarla a los registros, con respaldo previo),
unir duplicados y ocultar valores que ya no se usan.
"""
import unicodedata
from dataclasses import dataclass
from datetime import datetime

from app import db


class CatalogValue(db.Model):
    __tablename__ = 'catalog_values'

    id = db.Column(db.Integer, primary_key=True)
    list_key = db.Column(db.String(40), nullable=False, index=True)
    value = db.Column(db.String(200), nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (db.UniqueConstraint('list_key', 'value', name='uq_catalog_value'),)


@dataclass
class Lista:
    key: str
    label: str
    help: str
    sources: tuple          # (('modulo:Clase', 'columna'), ...)
    fields: dict            # endpoint -> campos del formulario que usan la lista


EQ = 'app.models.equipment:Equipment'
SP = 'app.blueprints.spare_parts.models:SparePart'
ST = 'app.blueprints.spare_parts.models:InventoryStock'
MV = 'app.blueprints.spare_parts.models:SparePartMovement'
TL = 'app.blueprints.tools.models:Tool'
EX = 'app.blueprints.external_services.models:ExternalService'
IN = 'app.blueprints.incidents.models:Incident'

LISTS = [
    Lista('failure_mode', 'Modos de falla', 'Cómo se manifiesta la falla al cerrar un correctivo (fuga, vibración, no arranca…).', (), {}),
    Lista('manufacturer', 'Fabricantes de equipos', 'Quién fabricó el equipo.', ((EQ, 'manufacturer'),),
          {'equipment.create_equipment': ('manufacturer',), 'equipment.edit_equipment': ('manufacturer',)}),
    Lista('brand', 'Marcas de refacciones y herramientas', 'Marca comercial.', ((SP, 'brand'), (TL, 'brand')),
          {'spare_parts.create': ('brand',), 'spare_parts.edit': ('brand',), 'tools.create': ('brand',), 'tools.edit': ('brand',)}),
    Lista('supplier', 'Proveedores', 'A quién se compra o quién da el servicio.', ((SP, 'supplier'), (EX, 'provider_name')),
          {'spare_parts.create': ('supplier',), 'spare_parts.edit': ('supplier',), 'external_services.create': ('provider_name',),
           'external_services.edit_service': ('provider_name',)}),
    Lista('equipment_category', 'Tipos de equipo', 'Motor, bomba, compresor…', ((EQ, 'category'),),
          {'equipment.create_equipment': ('category',), 'equipment.edit_equipment': ('category',)}),
    Lista('location', 'Ubicaciones de planta', 'Dónde está el equipo.', ((EQ, 'location'), (IN, 'location')),
          {'equipment.create_equipment': ('location',), 'equipment.edit_equipment': ('location',), 'incidents.create': ('location',),
           'work_orders.create_order': ('temporary_location',)}),
    Lista('plant_section', 'Secciones de planta', 'Línea, nave o sección.', ((EQ, 'plant_section'),),
          {'equipment.create_equipment': ('plant_section',), 'equipment.edit_equipment': ('plant_section',)}),
    Lista('spare_category', 'Categorías de refacciones', 'Agrupa refacciones parecidas.', ((SP, 'category'),),
          {'spare_parts.create': ('category',), 'spare_parts.edit': ('category',)}),
    Lista('unit', 'Unidades de medida', 'Pieza, litro, metro, kilo…', ((SP, 'unit'),),
          {'spare_parts.create': ('unit',), 'spare_parts.edit': ('unit',)}),
    Lista('warehouse', 'Almacenes', 'Dónde se guardan las existencias.', ((ST, 'warehouse'), (MV, 'warehouse')),
          {'spare_parts.add_movement': ('warehouse',)}),
    Lista('shelf', 'Ubicaciones de almacén', 'Estante o anaquel.', ((ST, 'location_shelf'),),
          {'spare_parts.create': ('location_shelf',)}),
    Lista('tool_location', 'Ubicaciones de herramientas', 'Dónde se guarda la herramienta.', ((TL, 'location'),),
          {'tools.create': ('location',), 'tools.edit': ('location',)}),
]
BY_KEY = {li.key: li for li in LISTS}


def _model(path):
    import importlib
    module, cls = path.split(':')
    return getattr(importlib.import_module(module), cls)


def fold(text):
    """Para comparar sin mayúsculas, acentos ni espacios dobles."""
    text = unicodedata.normalize('NFKD', (text or '').strip().lower())
    return ' '.join(''.join(c for c in text if not unicodedata.combining(c)).split())


def used_values(key):
    """{valor: veces usado} en los registros."""
    counts = {}
    if key == 'failure_mode':        # se guarda por id en la OT
        try:
            from app.models.work_order import WorkOrder
            for value, n in (db.session.query(CatalogValue.value, db.func.count(WorkOrder.id))
                             .join(WorkOrder, WorkOrder.failure_mode_id == CatalogValue.id).group_by(CatalogValue.value)):
                counts[value] = n
        except Exception:
            db.session.rollback()
    for path, column in BY_KEY[key].sources:
        try:
            model = _model(path)
            col = getattr(model, column)
            for value, n in db.session.query(col, db.func.count()).filter(col.isnot(None), col != '').group_by(col):
                counts[value] = counts.get(value, 0) + n
        except Exception:
            db.session.rollback()
    return counts


def rows(key):
    """[{value, uses, active, stored, id}] ordenado alfabéticamente."""
    stored = {c.value: c for c in CatalogValue.query.filter_by(list_key=key)}
    used = used_values(key)
    out = []
    for value in set(stored) | set(used):
        c = stored.get(value)
        out.append({'value': value, 'uses': used.get(value, 0), 'active': c.is_active if c else True,
                    'stored': bool(c), 'id': c.id if c else None})
    return sorted(out, key=lambda r: fold(r['value']))


def duplicates(key):
    """Grupos de valores que se escriben distinto pero son lo mismo («SIEMENS», «Siemens », «siemens»)."""
    groups = {}
    for r in rows(key):
        groups.setdefault(fold(r['value']), []).append(r)
    return [g for g in groups.values() if len(g) > 1]


def suggestions(key):
    try:
        return [r['value'] for r in rows(key) if r['active']][:500]
    except Exception:
        db.session.rollback()
        return []


def key_for(endpoint, field):
    for li in LISTS:
        if field in li.fields.get(endpoint, ()):
            return li.key
    return None


def canonical(endpoint, field, value):
    """Si el valor ya existe escrito de otra forma, se usa la escritura de la lista."""
    key = key_for(endpoint, field)
    if not key or not value:
        return value
    target = fold(value)
    try:
        active = [r for r in rows(key) if fold(r['value']) == target]
    except Exception:
        db.session.rollback()
        return value
    if not active or any(r['value'] == value for r in active):
        return value
    best = sorted(active, key=lambda r: (not r['stored'], -r['uses']))[0]
    return best['value']


def rename(key, old, new, apply_to_records, user):
    """Corrige la escritura de un valor. Con ``apply_to_records`` cambia también los registros (con respaldo)."""
    from app.core.access import audit
    from app.core import backup
    new = (new or '').strip()
    if not new:
        raise ValueError('Escribe el nuevo valor.')
    changed = 0
    backup_name = None
    if apply_to_records:
        uses = used_values(key).get(old, 0)
        if uses:
            backup_name = backup.create_backup('pre-catalogo', user, include_files=False,
                                               notes=f'Antes de cambiar «{old}» por «{new}» en {BY_KEY[key].label}')
        for path, column in BY_KEY[key].sources:
            model = _model(path)
            col = getattr(model, column)
            changed += model.query.filter(col == old).update({column: new}, synchronize_session=False)
    item = CatalogValue.query.filter_by(list_key=key, value=old).first()
    target = CatalogValue.query.filter_by(list_key=key, value=new).first()
    if item and target and item is not target:
        if key == 'failure_mode':    # las OTs apuntan por id: se pasan al valor que queda
            from app.models.work_order import WorkOrder
            changed += WorkOrder.query.filter_by(failure_mode_id=item.id).update({'failure_mode_id': target.id}, synchronize_session=False)
        db.session.delete(item)
    elif item:
        item.value = new
    elif not target:
        db.session.add(CatalogValue(list_key=key, value=new, created_by_id=user.id))
    if not apply_to_records:
        # Lo viejo deja de sugerirse; los registros conservan su texto
        old_item = CatalogValue.query.filter_by(list_key=key, value=old).first()
        if not old_item and used_values(key).get(old):
            db.session.add(CatalogValue(list_key=key, value=old, is_active=False, created_by_id=user.id))
    db.session.commit()
    audit('catalogs', f'Lista {BY_KEY[key].label}: «{old}» → «{new}»',
          f'{changed} registro(s) actualizados' + (f'; respaldo {backup_name}' if backup_name else ''), user)
    return changed


def add(key, value, user):
    from app.core.access import audit
    value = ' '.join((value or '').split())
    if not value:
        raise ValueError('Escribe el valor.')
    same = [r for r in rows(key) if fold(r['value']) == fold(value)]
    if same:
        raise ValueError(f'Ya existe como «{same[0]["value"]}».')
    db.session.add(CatalogValue(list_key=key, value=value[:200], created_by_id=user.id))
    db.session.commit()
    audit('catalogs', f'Lista {BY_KEY[key].label}: nuevo valor', value, user)


def set_active(key, value, active, user):
    from app.core.access import audit
    item = CatalogValue.query.filter_by(list_key=key, value=value).first()
    if not item:
        item = CatalogValue(list_key=key, value=value, created_by_id=user.id)
        db.session.add(item)
    item.is_active = bool(active)
    db.session.commit()
    audit('catalogs', f'Lista {BY_KEY[key].label}: {"mostrar" if active else "ocultar"}', value, user)


def remove(key, value, user):
    from app.core.access import audit
    if used_values(key).get(value):
        raise ValueError('Está en uso: ocúltalo en lugar de borrarlo, o corrige primero los registros.')
    CatalogValue.query.filter_by(list_key=key, value=value).delete()
    db.session.commit()
    audit('catalogs', f'Lista {BY_KEY[key].label}: valor borrado', value, user)
