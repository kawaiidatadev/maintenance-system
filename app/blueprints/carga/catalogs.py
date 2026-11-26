"""Catálogos que se pueden cargar desde Excel (ver framework.py para las reglas comunes)."""
from decimal import Decimal

from sqlalchemy import func

from app import db
from app.blueprints.carga.framework import Col, Importer, norm, ref_list, ref_lookup, register, resolve


def _by_code(model, value, column='code'):
    if value in (None, ''):
        return None
    return model.query.filter(func.lower(getattr(model, column)) == str(value).strip().lower()).first()


def _set(obj, data, mapping):
    """Copia sólo las columnas que vinieron en la fila (None = el usuario escribió «-» para borrar)."""
    for col, attr in mapping.items():
        if col in data:
            setattr(obj, attr, data[col])


# ---------------------------------------------------------------------------------------------------------
# Búsquedas por código para relaciones y listas desplegables
# ---------------------------------------------------------------------------------------------------------
@ref_lookup('ubicaciones')
def _loc(value):
    from app.blueprints.assets.models import AssetLocation
    return _by_code(AssetLocation, value)


@ref_list('ubicaciones')
def _loc_list():
    from app.blueprints.assets.models import AssetLocation
    return [l.code for l in AssetLocation.query.filter_by(is_active=True).order_by(AssetLocation.code)]


@ref_lookup('sistemas')
def _sys(value):
    from app.models.system import System
    return _by_code(System, value)


@ref_list('sistemas')
def _sys_list():
    from app.models.system import System
    return [s.code for s in System.query.order_by(System.code)]


@ref_lookup('equipos')
def _eq(value):
    from app.models.equipment import Equipment
    return _by_code(Equipment, value)


@ref_list('equipos')
def _eq_list():
    from app.models.equipment import Equipment
    return [e.code for e in Equipment.query.filter(Equipment.status != 'Retirado').order_by(Equipment.code)]


@ref_lookup('refacciones')
def _sp(value):
    from app.blueprints.spare_parts.models import SparePart
    return _by_code(SparePart, value)


@ref_list('refacciones')
def _sp_list():
    from app.blueprints.spare_parts.models import SparePart
    return [p.code for p in SparePart.query.filter_by(is_active=True).order_by(SparePart.code)]


def _currencies():
    try:
        from app.utils.currency_utils import get_currency_choices
        return [(code, code) for code, _ in get_currency_choices(include_empty=False)] or [('MXN', 'MXN')]
    except Exception:
        return [('MXN', 'MXN'), ('USD', 'USD')]


# ---------------------------------------------------------------------------------------------------------
# Ubicaciones técnicas
# ---------------------------------------------------------------------------------------------------------
def _levels():
    from app.blueprints.assets.models import LEVELS
    return list(LEVELS)


@register
class Ubicaciones(Importer):
    key = 'ubicaciones'
    title = 'Ubicaciones técnicas'
    icon = 'fa-sitemap'
    module = 'equipment'
    list_endpoint = 'assets.hierarchy'
    self_ref = 'padre'
    description = 'Planta › edificio › área › línea › zona. El padre se indica con su código.'
    columns = [
        Col('codigo', 'Código', 'code', True, help='Código único, p. ej. P1-L2.', example='P1-L2', width=14, max_len=40),
        Col('nombre', 'Nombre', 'text', True, example='Línea 2 de ensamble', width=30, max_len=150),
        Col('nivel', 'Nivel', 'choice', True, choices=_levels, example='Línea', width=16),
        Col('padre', 'Código del padre', 'ref', ref='ubicaciones', help='Ubicación que la contiene (vacío = nivel superior).',
            example='P1', width=16),
        Col('descripcion', 'Descripción', 'longtext', example='', width=40),
        Col('activa', 'Activa', 'bool', example='Sí', width=10),
    ]

    def find(self, key):
        return _loc(key)

    def save(self, obj, data, ctx):
        from app.blueprints.assets.models import AssetLocation
        if obj is None:
            obj = AssetLocation(code=data['codigo'], is_active=True)
            db.session.add(obj)
        _set(obj, data, {'codigo': 'code', 'nombre': 'name', 'nivel': 'level', 'descripcion': 'description'})
        if 'activa' in data:
            obj.is_active = data['activa'] is not False
        return obj

    def link_self(self, obj, target):
        if target is not None:
            node, seen = target, set()
            while node is not None and node.id not in seen:
                if node.id == obj.id:
                    raise ValueError(f'La ubicación {obj.code} no puede quedar dentro de sí misma.')
                seen.add(node.id)
                node = node.parent if hasattr(node, 'parent') else None
        obj.parent_id = target.id if target is not None else None

    def export_rows(self):
        from app.blueprints.assets.models import LEVEL_LABELS, AssetLocation
        rows = []
        for l in AssetLocation.query.order_by(AssetLocation.code):
            parent = db.session.get(AssetLocation, l.parent_id) if l.parent_id else None
            rows.append({'codigo': l.code, 'nombre': l.name, 'nivel': LEVEL_LABELS.get(l.level, l.level),
                         'padre': parent.code if parent else None, 'descripcion': l.description,
                         'activa': bool(l.is_active)})
        return rows


# ---------------------------------------------------------------------------------------------------------
# Sistemas
# ---------------------------------------------------------------------------------------------------------
@register
class Sistemas(Importer):
    key = 'sistemas'
    title = 'Sistemas'
    icon = 'fa-project-diagram'
    module = 'equipment'
    list_endpoint = 'equipment.systems'
    description = 'Agrupaciones de equipos (p. ej. aire comprimido, enfriamiento).'
    columns = [
        Col('codigo', 'Código', 'code', True, example='AIRE', width=14, max_len=20),
        Col('nombre', 'Nombre', 'text', True, example='Aire comprimido', width=30, max_len=100),
        Col('ubicacion', 'Ubicación', 'text', example='Cuarto de máquinas', width=24, max_len=100),
        Col('descripcion', 'Descripción', 'longtext', width=40),
    ]

    def find(self, key):
        return _sys(key)

    def save(self, obj, data, ctx):
        from app.models.system import System
        if obj is None:
            obj = System(code=data['codigo'])
            db.session.add(obj)
        _set(obj, data, {'codigo': 'code', 'nombre': 'name', 'ubicacion': 'location', 'descripcion': 'description'})
        return obj

    def export_rows(self):
        from app.models.system import System
        return [{'codigo': s.code, 'nombre': s.name, 'ubicacion': s.location, 'descripcion': s.description}
                for s in System.query.order_by(System.code)]


# ---------------------------------------------------------------------------------------------------------
# Equipos
# ---------------------------------------------------------------------------------------------------------
EQUIPMENT_STATUS = [('Operativo', 'Operativo'), ('Mantenimiento', 'Mantenimiento'),
                    ('Fuera de Servicio', 'Fuera de servicio'), ('Retirado', 'Retirado')]


def _asset_levels():
    from app.blueprints.assets.models import ASSET_LEVELS
    return list(ASSET_LEVELS)


def _strategies():
    from app.blueprints.assets.models import STRATEGIES
    return [(k, label.split(' (')[0]) for k, label in STRATEGIES]


@register
class Equipos(Importer):
    key = 'equipos'
    title = 'Equipos'
    icon = 'fa-microchip'
    module = 'equipment'
    list_endpoint = 'equipment.list_equipment'
    self_ref = 'padre'
    limit_entity = 'equipment'
    description = 'Equipos, subconjuntos y componentes con su ubicación, sistema y datos técnicos.'
    notes = ['Para un componente, escribe en «Código del padre» el código del equipo al que pertenece.',
             'La criticidad A/B/C también se puede calcular después en Equipos › Criticidad.']
    columns = [
        Col('codigo', 'Código', 'code', True, help='Único. Respeta tu codificación de activos.', example='EQ-015', width=14,
            max_len=50),
        Col('nombre', 'Nombre', 'text', True, example='Compresor de tornillo 50 HP', width=30, max_len=100),
        Col('categoria', 'Tipo / categoría', 'text', example='Compresor', width=18, max_len=50),
        Col('nivel', 'Nivel', 'choice', choices=_asset_levels, example='Equipo', width=14),
        Col('padre', 'Código del padre', 'ref', ref='equipos', help='Sólo para subconjuntos o componentes.', width=16),
        Col('ubicacion_tecnica', 'Ubicación técnica', 'ref', ref='ubicaciones', example='P1-CM', width=16),
        Col('sistema', 'Sistema', 'ref', ref='sistemas', example='AIRE', width=14),
        Col('ubicacion', 'Ubicación (texto)', 'text', example='Cuarto de máquinas', width=20, max_len=100),
        Col('seccion', 'Sección de planta', 'text', width=16, max_len=50),
        Col('estado', 'Estado', 'choice', choices=EQUIPMENT_STATUS, example='Operativo', width=16),
        Col('criticidad', 'Criticidad', 'choice', choices=[('A', 'A'), ('B', 'B'), ('C', 'C')], example='A', width=11),
        Col('estrategias', 'Estrategias', 'multi', choices=_strategies,
            example='Preventivo sistemático, Basado en condición / inspección', width=28),
        Col('fabricante', 'Fabricante', 'text', example='Atlas Copco', width=18, max_len=100),
        Col('modelo', 'Modelo', 'text', example='GA37', width=14, max_len=100),
        Col('serie', 'Número de serie', 'text', width=16, max_len=100),
        Col('especialidad', 'Especialidad recomendada', 'text', example='Mecánica', width=18, max_len=50),
        Col('fecha_instalacion', 'Fecha de instalación', 'date', example='15/03/2021', width=14),
        Col('fecha_arranque', 'Fecha de puesta en marcha', 'date', width=14),
        Col('vida_util_horas', 'Vida útil (horas)', 'num', example=60000, width=12),
        Col('garantia_hasta', 'Garantía hasta', 'date', width=14),
        Col('moneda', 'Moneda', 'choice', choices=_currencies, example='MXN', width=10),
        Col('costo', 'Costo del equipo', 'money', example=450000, width=14),
        Col('costo_paro_hora', 'Costo de paro por hora', 'money', example=3500, width=14),
        Col('descripcion', 'Descripción', 'longtext', width=40),
    ]

    def find(self, key):
        return _eq(key)

    def extra_checks(self, data, existing, result):
        if data.get('nivel') in ('subconjunto', 'componente') and 'padre' not in data and \
                not (existing is not None and existing.parent_id):
            result.warnings.append('Es subconjunto/componente pero no tiene «Código del padre»')

    def save(self, obj, data, ctx):
        from app.models.equipment import Equipment
        new = obj is None
        if new:
            obj = Equipment(code=data['codigo'], status='Operativo', currency_code='MXN', asset_level='equipo')
            db.session.add(obj)
        _set(obj, data, {'codigo': 'code', 'nombre': 'name', 'categoria': 'category', 'ubicacion': 'location',
                         'seccion': 'plant_section', 'fabricante': 'manufacturer', 'modelo': 'model',
                         'serie': 'serial_number', 'especialidad': 'recommended_specialty',
                         'fecha_instalacion': 'installation_date', 'fecha_arranque': 'commissioning_date',
                         'vida_util_horas': 'estimated_life_hours', 'garantia_hasta': 'warranty_until',
                         'descripcion': 'description', 'criticidad': 'criticality'})
        if data.get('estado'):
            obj.status = data['estado']
        if data.get('nivel'):
            obj.asset_level = data['nivel']
        if data.get('moneda'):
            obj.currency_code = data['moneda']
        if 'estrategias' in data:
            obj.strategies = ','.join(data['estrategias'] or []) or None
        if 'ubicacion_tecnica' in data:
            loc = resolve('ubicaciones', data['ubicacion_tecnica'])
            obj.location_id = loc.id if loc else None
        if 'sistema' in data:
            system = resolve('sistemas', data['sistema'])
            obj.system_id = system.id if system else None
        for col, attr in (('costo', 'equipment_cost'), ('costo_paro_hora', 'downtime_cost')):
            if col in data:
                setattr(obj, attr, float(data[col]) if data[col] is not None else None)   # igual que el formulario
        obj.calculate_repair_cost()
        if new:
            obj.update_operating_hours()
        if obj.estimated_life_hours and obj.total_operating_hours is not None:
            obj.life_remaining_hours = max(0.0, float(obj.estimated_life_hours) - float(obj.total_operating_hours or 0))
        return obj

    def link_self(self, obj, target):
        if target is not None:
            if target.id == obj.id or obj.id in [a.id for a in target.ancestors]:
                raise ValueError(f'El equipo {obj.code} no puede pertenecer a sí mismo ni a uno de sus componentes.')
            if obj.asset_level == 'equipo':
                obj.asset_level = 'subconjunto'
        obj.parent_id = target.id if target is not None else None

    def export_rows(self):
        from app.models.equipment import Equipment
        from app.blueprints.assets.models import ASSET_LEVEL_LABELS, STRATEGY_LABELS
        rows = []
        for e in Equipment.query.order_by(Equipment.code):
            rows.append({
                'codigo': e.code, 'nombre': e.name, 'categoria': e.category,
                'nivel': ASSET_LEVEL_LABELS.get(e.asset_level or 'equipo'), 'padre': e.parent.code if e.parent else None,
                'ubicacion_tecnica': _loc_code(e.location_id),
                'sistema': e.system.code if e.system else None, 'ubicacion': e.location, 'seccion': e.plant_section,
                'estado': dict(EQUIPMENT_STATUS).get(e.status, e.status), 'criticidad': e.criticality,
                'estrategias': [STRATEGY_LABELS[s].split(' (')[0] for s in (e.strategies or '').split(',') if s in STRATEGY_LABELS],
                'fabricante': e.manufacturer, 'modelo': e.model, 'serie': e.serial_number,
                'especialidad': e.recommended_specialty, 'fecha_instalacion': e.installation_date,
                'fecha_arranque': e.commissioning_date, 'vida_util_horas': e.estimated_life_hours,
                'garantia_hasta': e.warranty_until, 'moneda': e.currency_code,
                'costo': float(e.equipment_cost) if e.equipment_cost is not None else None,
                'costo_paro_hora': float(e.downtime_cost) if e.downtime_cost is not None else None,
                'descripcion': e.description})
        return rows


def _loc_code(location_id):
    if not location_id:
        return None
    from app.blueprints.assets.models import AssetLocation
    loc = db.session.get(AssetLocation, location_id)
    return loc.code if loc else None


# ---------------------------------------------------------------------------------------------------------
# Refacciones y consumibles (con su existencia por almacén)
# ---------------------------------------------------------------------------------------------------------
@register
class Refacciones(Importer):
    key = 'refacciones'
    title = 'Refacciones y consumibles'
    icon = 'fa-boxes'
    module = 'spare_parts'
    list_endpoint = 'spare_parts.index'
    description = 'Artículos de inventario con su almacén, ubicación y niveles mínimo/máximo.'
    notes = ['La existencia NO se cambia con este archivo: usa movimientos de inventario.',
             '«Existencia inicial» sólo aplica a artículos nuevos y queda registrada como movimiento de entrada.']
    columns = [
        Col('codigo', 'Código', 'code', True, example='REF-0101', width=14, max_len=50),
        Col('nombre', 'Nombre', 'text', True, example='Rodamiento 6204-2RS', width=30, max_len=200),
        Col('tipo', 'Tipo', 'choice', choices=[('spare', 'Refacción'), ('consumable', 'Consumible')], example='Refacción',
            width=13),
        Col('unidad', 'Unidad', 'text', example='pieza', width=10, max_len=20),
        Col('categoria', 'Categoría', 'text', example='Rodamientos', width=16, max_len=50),
        Col('criticidad', 'Criticidad', 'choice', choices=[('low', 'Baja'), ('medium', 'Media'), ('high', 'Alta'),
                                                           ('critical', 'Crítica')], example='Media', width=11),
        Col('marca', 'Marca', 'text', example='SKF', width=14, max_len=100),
        Col('modelo', 'Modelo / número de parte', 'text', example='6204-2RS', width=18, max_len=100),
        Col('proveedor', 'Proveedor', 'text', width=20, max_len=200),
        Col('no_parte_proveedor', 'N.º de parte del proveedor', 'text', width=18, max_len=100),
        Col('moneda', 'Moneda', 'choice', choices=_currencies, example='MXN', width=10),
        Col('precio_unitario', 'Precio unitario', 'money', example=98, width=12),
        Col('almacen', 'Almacén', 'text', example='General', width=12, max_len=50),
        Col('ubicacion', 'Ubicación en almacén', 'text', example='B-02-01', width=14, max_len=50),
        Col('stock_minimo', 'Mínimo', 'num', example=4, width=10),
        Col('punto_pedido', 'Punto de pedido', 'num', example=5, width=10),
        Col('stock_maximo', 'Máximo', 'num', example=20, width=10),
        Col('stock_inicial', 'Existencia inicial', 'num', help='Sólo para artículos nuevos.', example=10, width=12),
        Col('descripcion', 'Descripción', 'longtext', width=36),
    ]

    def find(self, key):
        return _sp(key)

    def extra_checks(self, data, existing, result):
        low, high = data.get('stock_minimo'), data.get('stock_maximo')
        if low is not None and high is not None and high < low:
            result.errors.append('«Máximo» no puede ser menor que «Mínimo»')
        if existing is not None and data.get('stock_inicial'):
            result.warnings.append('«Existencia inicial» se ignora porque el artículo ya existe')

    def save(self, obj, data, ctx):
        from app.blueprints.spare_parts.models import InventoryStock, SparePart
        from app.core.settings_schema import cfg
        new = obj is None
        if new:
            obj = SparePart(code=data['codigo'], is_active=True, item_type=data.get('tipo') or 'spare')
            db.session.add(obj)
        _set(obj, data, {'codigo': 'code', 'nombre': 'name', 'unidad': 'unit', 'categoria': 'category',
                         'marca': 'brand', 'modelo': 'model', 'proveedor': 'supplier',
                         'no_parte_proveedor': 'supplier_part_number', 'descripcion': 'description'})
        if data.get('tipo'):
            obj.item_type = data['tipo']
        if data.get('criticidad'):
            obj.criticality = data['criticidad']
        if data.get('moneda') and hasattr(obj, 'currency_code'):
            obj.currency_code = data['moneda']
        if 'precio_unitario' in data:
            obj.unit_price = Decimal(str(data['precio_unitario'])) if data['precio_unitario'] is not None else None
        db.session.flush()
        stock_cols = ('almacen', 'ubicacion', 'stock_minimo', 'punto_pedido', 'stock_maximo')
        if new or any(c in data for c in stock_cols):
            default_wh = cfg('inventory.default_warehouse') or 'General'
            warehouse = data.get('almacen') or default_wh
            stock = InventoryStock.query.filter_by(spare_part_id=obj.id, warehouse=warehouse).first()
            if stock is None:
                stock = InventoryStock(spare_part_id=obj.id, warehouse=warehouse, current_stock=0)
                db.session.add(stock)
            if 'ubicacion' in data:
                stock.location_shelf = data['ubicacion']
            for col, attr in (('stock_minimo', 'minimum_stock'), ('stock_maximo', 'maximum_stock'),
                              ('punto_pedido', 'reorder_point')):
                if col in data:
                    setattr(stock, attr, Decimal(str(data[col])) if data[col] is not None else None)
            initial = data.get('stock_inicial')
            if new and initial and initial > 0:
                part_id, user_id = obj.id, ctx.get('user_id')

                def _initial(part_id=part_id, qty=initial, wh=warehouse):
                    from app.blueprints.spare_parts.services import add_stock
                    add_stock(part_id, qty, wh, 'Carga masiva', 'Existencia inicial por carga desde Excel', user_id)
                ctx.setdefault('after', []).append(_initial)
        return obj

    def export_rows(self):
        from app.blueprints.spare_parts.models import InventoryStock, SparePart
        rows = []
        for p in SparePart.query.order_by(SparePart.code):
            stocks = InventoryStock.query.filter_by(spare_part_id=p.id).order_by(InventoryStock.warehouse).all() or [None]
            for s in stocks:
                rows.append({
                    'codigo': p.code, 'nombre': p.name, 'tipo': 'Consumible' if p.item_type == 'consumable' else 'Refacción',
                    'unidad': p.unit, 'categoria': p.category,
                    'criticidad': {'low': 'Baja', 'medium': 'Media', 'high': 'Alta', 'critical': 'Crítica'}.get(p.criticality),
                    'marca': p.brand, 'modelo': p.model, 'proveedor': p.supplier,
                    'no_parte_proveedor': p.supplier_part_number, 'moneda': getattr(p, 'currency_code', None),
                    'precio_unitario': float(p.unit_price) if p.unit_price is not None else None,
                    'almacen': s.warehouse if s else None, 'ubicacion': s.location_shelf if s else None,
                    'stock_minimo': float(s.minimum_stock) if s and s.minimum_stock is not None else None,
                    'punto_pedido': float(s.reorder_point) if s and s.reorder_point is not None else None,
                    'stock_maximo': float(s.maximum_stock) if s and s.maximum_stock is not None else None,
                    'descripcion': p.description})
                break   # una fila por artículo (el almacén principal); otros almacenes se agregan con filas extra
        return rows


# ---------------------------------------------------------------------------------------------------------
# Relación equipo ↔ refacción (lista de materiales del equipo)
# ---------------------------------------------------------------------------------------------------------
@register
class EquipoRefaccion(Importer):
    key = 'equipo-refaccion'
    title = 'Refacciones por equipo'
    icon = 'fa-link'
    module = 'equipment'
    key_cols = ('equipo', 'refaccion')
    list_endpoint = 'equipment.list_equipment'
    description = 'Qué refacciones usa cada equipo y cuántas (su lista de materiales).'
    notes = ['Cada combinación equipo + refacción aparece una sola vez; si ya existe se actualiza la cantidad.']
    columns = [
        Col('equipo', 'Código del equipo', 'ref', True, ref='equipos', example='EQ-015', width=16),
        Col('refaccion', 'Código de la refacción', 'ref', True, ref='refacciones', example='REF-0101', width=18),
        Col('cantidad', 'Cantidad requerida', 'num', example=2, width=12),
        Col('notas', 'Notas', 'text', example='Lado acople', width=30),
    ]

    def find(self, key):
        from app.blueprints.spare_parts.models import EquipmentSparePart
        eq, sp = (resolve('equipos', key[0]), resolve('refacciones', key[1])) if isinstance(key, tuple) else (None, None)
        if eq is None or sp is None:
            return None
        return EquipmentSparePart.query.filter_by(equipment_id=eq.id, spare_part_id=sp.id).first()

    def extra_checks(self, data, existing, result):
        if data.get('cantidad') is not None and data['cantidad'] <= 0:
            result.errors.append('«Cantidad requerida» debe ser mayor que cero')

    def save(self, obj, data, ctx):
        from app.blueprints.spare_parts.models import EquipmentSparePart
        if obj is None:
            eq, sp = resolve('equipos', data['equipo']), resolve('refacciones', data['refaccion'])
            obj = EquipmentSparePart(equipment_id=eq.id, spare_part_id=sp.id, quantity_required=1)
            db.session.add(obj)
        if data.get('cantidad') is not None:
            obj.quantity_required = Decimal(str(data['cantidad']))
        if 'notas' in data:
            obj.notes = data['notas']
        return obj

    def export_rows(self):
        from app.blueprints.spare_parts.models import EquipmentSparePart, SparePart
        from app.models.equipment import Equipment
        q = (db.session.query(EquipmentSparePart, Equipment, SparePart)
             .join(Equipment, Equipment.id == EquipmentSparePart.equipment_id)
             .join(SparePart, SparePart.id == EquipmentSparePart.spare_part_id).order_by(Equipment.code, SparePart.code))
        return [{'equipo': e.code, 'refaccion': p.code, 'cantidad': float(l.quantity_required or 1), 'notas': l.notes}
                for l, e, p in q]


# ---------------------------------------------------------------------------------------------------------
# Herramientas
# ---------------------------------------------------------------------------------------------------------
def _tool_status():
    from app.blueprints.tools.models import TOOL_STATUSES
    return [(k, v[0]) for k, v in TOOL_STATUSES.items()]


def _tool_categories():
    from app.blueprints.tools.models import TOOL_CATEGORIES
    return [(c, c) for c in TOOL_CATEGORIES]


@register
class Herramientas(Importer):
    key = 'herramientas'
    title = 'Herramientas'
    icon = 'fa-wrench'
    module = 'tools'
    list_endpoint = 'tools.index'
    description = 'Herramientas del taller con cantidad, ubicación y calibración.'
    columns = [
        Col('codigo', 'Código', 'code', True, example='HER-001', width=14, max_len=50),
        Col('nombre', 'Nombre', 'text', True, example='Torquímetro 1/2" 20-200 Nm', width=30, max_len=150),
        Col('categoria', 'Categoría', 'choice', choices=_tool_categories, example='Medición / calibración', width=20),
        Col('marca', 'Marca', 'text', width=14, max_len=100),
        Col('modelo', 'Modelo', 'text', width=14, max_len=100),
        Col('serie', 'Número de serie', 'text', width=16, max_len=100),
        Col('ubicacion', 'Ubicación', 'text', example='Taller, gabinete 2', width=20, max_len=150),
        Col('cantidad', 'Cantidad', 'int', example=1, width=10),
        Col('estado', 'Estado', 'choice', choices=_tool_status, example='Disponible', width=16),
        Col('requiere_calibracion', 'Requiere calibración', 'bool', example='Sí', width=12),
        Col('calibracion_vence', 'Calibración vence', 'date', example='30/06/2027', width=14),
        Col('descripcion', 'Descripción', 'longtext', width=36),
    ]

    def find(self, key):
        from app.blueprints.tools.models import Tool
        return _by_code(Tool, key)

    def extra_checks(self, data, existing, result):
        if data.get('cantidad') is not None and data['cantidad'] < 1:
            result.errors.append('«Cantidad» debe ser al menos 1')

    def save(self, obj, data, ctx):
        from app.blueprints.tools.models import Tool
        if obj is None:
            obj = Tool(code=data['codigo'], is_active=True, quantity=1, status='available')
            db.session.add(obj)
        _set(obj, data, {'codigo': 'code', 'nombre': 'name', 'marca': 'brand', 'modelo': 'model',
                         'serie': 'serial_number', 'ubicacion': 'location', 'descripcion': 'description',
                         'calibracion_vence': 'calibration_due'})
        for col, attr in (('categoria', 'category'), ('estado', 'status'), ('cantidad', 'quantity')):
            if data.get(col) is not None:
                setattr(obj, attr, data[col])
        if 'requiere_calibracion' in data:
            obj.requires_calibration = bool(data['requiere_calibracion'])
        return obj

    def export_rows(self):
        from app.blueprints.tools.models import TOOL_STATUSES, Tool
        return [{'codigo': t.code, 'nombre': t.name, 'categoria': t.category, 'marca': t.brand, 'modelo': t.model,
                 'serie': t.serial_number, 'ubicacion': t.location, 'cantidad': t.quantity,
                 'estado': TOOL_STATUSES.get(t.status, (t.status,))[0], 'requiere_calibracion': bool(t.requires_calibration),
                 'calibracion_vence': t.calibration_due, 'descripcion': t.description}
                for t in Tool.query.filter_by(is_active=True).order_by(Tool.code)]


# ---------------------------------------------------------------------------------------------------------
# Actividades estándar (catálogo para armar planes)
# ---------------------------------------------------------------------------------------------------------
FREQ_TYPES = [('days', 'Días'), ('weeks', 'Semanas'), ('months', 'Meses'), ('years', 'Años')]


@register
class Actividades(Importer):
    key = 'actividades'
    title = 'Actividades estándar'
    icon = 'fa-list-check'
    module = 'preventive'
    key_cols = ('nombre',)
    list_endpoint = 'preventive.catalog'
    description = 'Catálogo de actividades tipo (lubricar, inspeccionar…) para armar planes preventivos.'
    notes = ['La actividad se identifica por su nombre: si ya existe una con el mismo nombre se actualiza.']
    columns = [
        Col('nombre', 'Nombre', 'text', True, example='Lubricar rodamientos del motor', width=34, max_len=200),
        Col('categoria', 'Categoría', 'text', example='Lubricación', width=16, max_len=50),
        Col('duracion_min', 'Duración estimada (min)', 'int', example=20, width=12),
        Col('frecuencia_valor', 'Cada', 'int', example=1, width=8),
        Col('frecuencia_tipo', 'Periodo', 'choice', choices=FREQ_TYPES, example='Meses', width=10),
        Col('requiere_paro', 'Requiere paro', 'bool', example='No', width=10),
        Col('requiere_calificacion', 'Requiere personal calificado', 'bool', example='No', width=12),
        Col('instrucciones', 'Instrucciones', 'longtext', example='Aplicar 2 disparos de grasa EP2 en cada punto.', width=40),
        Col('descripcion', 'Descripción', 'longtext', width=30),
    ]

    def find(self, key):
        from app.models.standard_activity import StandardActivity
        wanted = norm(key)
        for a in StandardActivity.query.filter(func.lower(StandardActivity.name) == str(key).strip().lower()):
            return a
        return next((a for a in StandardActivity.query.all() if norm(a.name) == wanted), None)

    def extra_checks(self, data, existing, result):
        if ('frecuencia_valor' in data) != ('frecuencia_tipo' in data) and existing is None:
            result.warnings.append('Para la frecuencia sugerida llena «Cada» y «Periodo»')

    def save(self, obj, data, ctx):
        from app.models.standard_activity import StandardActivity
        if obj is None:
            obj = StandardActivity(name=data['nombre'], is_active=True)
            db.session.add(obj)
        _set(obj, data, {'nombre': 'name', 'categoria': 'category', 'duracion_min': 'estimated_duration_min',
                         'frecuencia_valor': 'default_freq_value', 'frecuencia_tipo': 'default_freq_type',
                         'instrucciones': 'instructions', 'descripcion': 'description'})
        for col, attr in (('requiere_paro', 'requires_shutdown'), ('requiere_calificacion', 'requires_qualification')):
            if col in data:
                setattr(obj, attr, bool(data[col]))
        return obj

    def export_rows(self):
        from app.models.standard_activity import StandardActivity
        return [{'nombre': a.name, 'categoria': a.category, 'duracion_min': a.estimated_duration_min,
                 'frecuencia_valor': a.default_freq_value,
                 'frecuencia_tipo': dict(FREQ_TYPES).get(a.default_freq_type) if a.default_freq_type else None,
                 'requiere_paro': bool(a.requires_shutdown), 'requiere_calificacion': bool(a.requires_qualification),
                 'instrucciones': a.instructions, 'descripcion': a.description}
                for a in StandardActivity.query.filter_by(is_active=True).order_by(StandardActivity.name)]
