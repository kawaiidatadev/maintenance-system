"""Intercambio con SAP Business One (sin duplicar información financiera).

Regla: cada dato tiene un solo sistema oficial (``SOURCE_OF_TRUTH``). SAMI es la fuente del mantenimiento (equipos,
órdenes, preventivos, horas, consumos por OT); SAP Business One lo es de lo financiero y comercial (artículos y su
costo, proveedores, órdenes de compra formales, entradas contables). SAMI no contabiliza: exporta lo que el ERP
necesita y toma del ERP los códigos que lo ligan.

Intercambio disponible:
  * Prueba de conexión al Service Layer (``/b1s/v1/Login``) con la contraseña cifrada en los ajustes.
  * Exportar consumos de refacciones por OT (para la salida de mercancía en B1, con ItemCode, almacén y centro de costo).
  * Exportar solicitudes de compra (OCs de SAMI en estado «solicitada») con los nombres de campo de B1.
  * Exportar el costo de mantenimiento por centro de costo (para conciliar contra la contabilidad, no para registrarlo).
  * Importar artículos (ItemCode, ItemName, precio) y proveedores (CardCode, CardName, RFC) desde una exportación de B1.
"""
import csv
import io
import json
from datetime import date, datetime

from app import db

MODES = (('none', 'Sin ERP: SAMI lleva proveedores y compras ligeras'),
         ('sap_b1', 'SAP Business One es el sistema oficial de compras, artículos, proveedores y contabilidad'))

SOURCE_OF_TRUTH = [
    # (dato, sistema oficial sin ERP, sistema oficial con SAP B1, cómo se liga)
    ('Equipos, ubicaciones técnicas y criticidad', 'SAMI', 'SAMI', 'Código del activo fijo y centro de costo en la ficha del equipo'),
    ('Órdenes de trabajo, preventivos, fallas y horas', 'SAMI', 'SAMI', '—'),
    ('Consumo de refacciones por OT', 'SAMI', 'SAMI registra; B1 da la salida contable', 'Exportación de consumos (ItemCode + almacén + centro de costo)'),
    ('Catálogo de artículos (código, descripción)', 'SAMI', 'SAP B1', 'Código en el ERP de cada refacción (ItemCode)'),
    ('Costo / precio de los artículos', 'SAMI (último precio de compra)', 'SAP B1', 'Importación de artículos con precio'),
    ('Existencias contables', 'SAMI', 'SAP B1 (SAMI lleva la existencia operativa del almacén de mantenimiento)', 'Conteo físico y conciliación'),
    ('Proveedores', 'SAMI', 'SAP B1', 'Código en el ERP de cada proveedor (CardCode)'),
    ('Órdenes de compra', 'SAMI (compras ligeras)', 'SAP B1 (SAMI sólo genera la solicitud y registra la recepción)', 'Folio del documento en el ERP en la OC'),
    ('Centros de costo', 'SAMI (texto en equipo y OT)', 'SAP B1', 'Mismo código de centro de costo (OcrCode)'),
    ('Contabilidad y pólizas', 'Fuera de SAMI', 'SAP B1', 'Resumen de costo por centro de costo para conciliar'),
    ('Nómina', 'Fuera de SAMI (SAMI usa el costo por hora)', 'Fuera de SAMI', 'Costo por hora en Personal y nómina'),
]


def mode():
    from app.models.setting import Setting
    return (Setting.get('erp.mode') or 'none').strip() or 'none'


def _warehouse_map():
    from app.models.setting import Setting
    out = {}
    for line in (Setting.get('erp.warehouse_map') or '').replace(';', '\n').splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            if k.strip():
                out[k.strip().lower()] = v.strip()
    return out


# ---------------------------------------------------------------------------------------------------------
# Conexión
# ---------------------------------------------------------------------------------------------------------
def test_connection():
    """(ok, mensaje). Inicia y cierra sesión en el Service Layer; nunca muestra la contraseña."""
    from app.models.setting import Setting
    from app.services.mailer import decrypt_secret
    url = (Setting.get('erp.b1_service_layer_url') or '').strip().rstrip('/')
    company = (Setting.get('erp.b1_company_db') or '').strip()
    user = (Setting.get('erp.b1_username') or '').strip()
    password = decrypt_secret(Setting.get('erp.b1_password') or '')
    if not (url and company and user and password):
        return False, 'Faltan datos: dirección del Service Layer, base de datos de la empresa, usuario y contraseña.'
    if not url.lower().startswith('https://'):
        return False, 'La dirección debe empezar con https:// (el Service Layer de SAP Business One usa HTTPS).'
    verify = str(Setting.get('erp.b1_verify_cert') or '1').lower() in ('1', 'true', 'on', 'yes', 'si', 'sí')
    import requests
    base = url if url.endswith('/b1s/v1') or url.endswith('/b1s/v2') else url + '/b1s/v1'
    try:
        s = requests.Session()
        r = s.post(base + '/Login', json={'CompanyDB': company, 'UserName': user, 'Password': password}, timeout=15, verify=verify)
        if r.status_code == 200:
            try:
                s.post(base + '/Logout', timeout=10, verify=verify)
            except Exception:   # noqa: BLE001
                pass
            return True, f'Conexión correcta con la empresa {company}.'
        try:
            detail = r.json().get('error', {}).get('message', {}).get('value') or r.text[:200]
        except ValueError:
            detail = r.text[:200]
        return False, f'El Service Layer respondió {r.status_code}: {detail}'
    except requests.exceptions.SSLError:
        return False, 'Certificado no válido. Si el servidor usa un certificado propio, desactiva «Verificar certificado».'
    except requests.exceptions.RequestException as exc:
        return False, f'No se pudo conectar: {exc.__class__.__name__}.'


# ---------------------------------------------------------------------------------------------------------
# Exportaciones
# ---------------------------------------------------------------------------------------------------------
def consumption_rows(date_from, date_to):
    from app.blueprints.consumables.models import ConsumptionRecord
    from app.models.work_order import WorkOrder
    wmap = _warehouse_map()
    q = ConsumptionRecord.query
    if date_from:
        q = q.filter(ConsumptionRecord.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        q = q.filter(ConsumptionRecord.created_at < datetime.combine(date_to, datetime.max.time()))
    rows = []
    for r in q.order_by(ConsumptionRecord.created_at):
        part = r.spare_part
        wo = db.session.get(WorkOrder, r.work_order_id) if r.work_order_id else None
        eq = wo.equipment if wo and wo.equipment else getattr(r, 'equipment', None)
        warehouse = getattr(r, 'warehouse', None) or 'General'
        rows.append({
            'DocDate': r.created_at.date().isoformat() if r.created_at else '',
            'ItemCode': (part.external_code if part else '') or '',
            'CodigoSAMI': part.code if part else '',
            'Descripcion': part.name if part else '',
            'Quantity': float(r.quantity or 0),
            'WarehouseCode': wmap.get(str(warehouse).lower(), warehouse),
            'CostingCode': (wo.cost_center if wo and wo.cost_center else (eq.cost_center if eq is not None and eq.cost_center else '')) or '',
            'OT': wo.number if wo else '',
            'Equipo': eq.code if eq is not None else '',
            'CostoUnitarioBase': float(r.unit_cost_base or 0) if getattr(r, 'unit_cost_base', None) is not None else '',
            'SinItemCode': '' if (part and part.external_code) else 'Falta ItemCode',
        })
    return rows


def purchase_request_rows():
    from app.models.purchasing import PurchaseOrder
    wmap = _warehouse_map()
    rows = []
    for po in PurchaseOrder.query.filter_by(status='solicitada').order_by(PurchaseOrder.created_at):
        for l in po.lines:
            rows.append({
                'NumAtCard': po.number,
                'CardCode': (po.supplier.external_code if po.supplier else '') or '',
                'Proveedor': po.supplier.name if po.supplier else '',
                'RequriedDate': po.expected_date.isoformat() if po.expected_date else '',
                'ItemCode': (l.spare_part.external_code if l.spare_part else '') or '',
                'ItemDescription': l.description or (l.spare_part.name if l.spare_part else ''),
                'Quantity': float(l.quantity or 0),
                'Price': float(l.unit_price or 0),
                'Currency': po.currency_code or '',
                'WarehouseCode': wmap.get((l.warehouse or 'General').lower(), l.warehouse or 'General'),
                'CostingCode': po.cost_center or '',
                'OT': po.work_order.number if po.work_order else '',
            })
    return rows


def cost_center_rows(date_from, date_to):
    from app.services.costs import RUBROS, period_costs
    summary = period_costs(date_from, date_to)
    by = {}
    for cost in summary.orders:
        o = cost.order
        cc = (o.cost_center or (o.equipment.cost_center if o.equipment else None) or 'Sin centro de costo')
        row = by.setdefault(cc, {r: 0.0 for r in RUBROS})
        for line in cost.lines:
            if line.conversion is not None and line.conversion.ok:
                row[line.rubro] += float(line.conversion.amount)
    for svc, conv in summary.services_without_order:
        cc = (svc.equipment.cost_center if svc.equipment else None) or 'Sin centro de costo'
        row = by.setdefault(cc, {r: 0.0 for r in RUBROS})
        if conv is not None and conv.ok:
            row['external'] += float(conv.amount)
    out = []
    for cc, row in sorted(by.items()):
        out.append({'CostingCode': cc, **{RUBROS[k]: round(v, 2) for k, v in row.items()}, 'Total': round(sum(row.values()), 2),
                    'Moneda': summary.currency})
    return out


def to_file(rows, fmt, name):
    """(bytes, mimetype, nombre) en csv, json o xlsx."""
    if fmt == 'json':
        return json.dumps(rows, ensure_ascii=False, indent=2, default=str).encode('utf-8'), 'application/json', f'{name}.json'
    if fmt == 'csv':
        buf = io.StringIO()
        if rows:
            w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        return ('﻿' + buf.getvalue()).encode('utf-8'), 'text/csv', f'{name}.csv'
    import openpyxl
    from openpyxl.styles import Font
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = name[:30]
    if rows:
        ws.append(list(rows[0].keys()))
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in rows:
            ws.append(list(r.values()))
    else:
        ws.append(['Sin datos en el periodo'])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', f'{name}.xlsx'


# ---------------------------------------------------------------------------------------------------------
# Importaciones desde una exportación de SAP B1 (Excel o CSV)
# ---------------------------------------------------------------------------------------------------------
def _read_table(stream, filename):
    name = (filename or '').lower()
    if name.endswith('.csv') or name.endswith('.txt'):
        text = stream.read().decode('utf-8-sig', errors='replace')
        sample = text[:2000]
        delim = '\t' if sample.count('\t') > sample.count(',') else (';' if sample.count(';') > sample.count(',') else ',')
        return [{k.strip(): (v or '').strip() for k, v in row.items() if k and k.strip()}
                for row in csv.DictReader(io.StringIO(text), delimiter=delim)]
    import openpyxl
    wb = openpyxl.load_workbook(stream, read_only=True, data_only=True)
    ws = wb.active
    it = ws.iter_rows(values_only=True)
    header = [str(h or '').strip() for h in next(it, [])]
    rows = []
    for values in it:
        if not any(v not in (None, '') for v in values):
            continue
        rows.append({header[i]: ('' if v is None else str(v).strip()) for i, v in enumerate(values) if i < len(header) and header[i]})
    return rows


def _pick(row, *names):
    low = {k.lower(): v for k, v in row.items() if k}
    for n in names:
        v = low.get(n.lower())
        if v not in (None, ''):
            return v
    return ''


def import_items(stream, filename, user=None, create_missing=False):
    """Liga refacciones con su ItemCode (por ItemCode ya guardado o por código igual) y, con SAP B1 como fuente,
    actualiza el precio. Respalda antes. Devuelve dict con contadores y los no encontrados."""
    from app.blueprints.spare_parts.models import SparePart
    from app.core.backup import create_backup
    rows = _read_table(stream, filename)
    if not rows:
        return {'linked': 0, 'priced': 0, 'created': 0, 'missing': [], 'rows': 0}
    try:
        create_backup('pre-erp-articulos', user, include_files=False, notes='Antes de importar artículos del ERP')
    except Exception:   # noqa: BLE001
        pass
    official = mode() == 'sap_b1'
    linked = priced = created = 0
    missing = []
    for row in rows:
        code = _pick(row, 'ItemCode', 'Código', 'Codigo', 'Número de artículo', 'Numero de articulo')
        name = _pick(row, 'ItemName', 'Descripción', 'Descripcion', 'Descripción del artículo')
        price = _pick(row, 'Price', 'Precio', 'AvgPrice', 'LastPurPrc', 'Último precio de compra')
        if not code:
            continue
        part = SparePart.query.filter_by(external_code=code).first() or SparePart.query.filter_by(code=code).first()
        if part is None and create_missing and name:
            part = SparePart(code=code[:50], name=name[:200], external_code=code[:60], is_active=True)
            db.session.add(part)
            created += 1
        if part is None:
            missing.append(code)
            continue
        if part.external_code != code:
            part.external_code = code[:60]
            linked += 1
        if official and price:
            try:
                value = float(str(price).replace(',', ''))
                if value > 0 and float(part.unit_price or 0) != value:
                    part.unit_price = value
                    priced += 1
            except ValueError:
                pass
    db.session.commit()
    return {'linked': linked, 'priced': priced, 'created': created, 'missing': missing[:200], 'rows': len(rows)}


def import_suppliers(stream, filename, user=None):
    """Crea o liga proveedores con su CardCode. Respalda antes."""
    from app.core.backup import create_backup
    from app.models.supplier import Supplier
    from app.services.masters import find_supplier, next_supplier_code
    rows = _read_table(stream, filename)
    if not rows:
        return {'created': 0, 'linked': 0, 'rows': 0}
    try:
        create_backup('pre-erp-proveedores', user, include_files=False, notes='Antes de importar proveedores del ERP')
    except Exception:   # noqa: BLE001
        pass
    created = linked = 0
    for row in rows:
        code = _pick(row, 'CardCode', 'Código', 'Codigo', 'Código de socio de negocios')
        name = _pick(row, 'CardName', 'Nombre', 'Nombre de socio de negocios', 'Razón social')
        if not code or not name:
            continue
        s = Supplier.query.filter_by(external_code=code).first() or find_supplier(name)
        if s is None:
            s = Supplier(code=next_supplier_code(), name=name[:200])
            db.session.add(s)
            db.session.flush()
            created += 1
        if s.external_code != code:
            s.external_code = code[:60]
            linked += 1
        s.tax_id = s.tax_id or (_pick(row, 'LicTradNum', 'RFC', 'Federal Tax ID') or None)
        s.phone = s.phone or (_pick(row, 'Phone1', 'Teléfono', 'Telefono') or None)
        s.email = s.email or (_pick(row, 'E_Mail', 'Correo', 'Email') or None)
    db.session.commit()
    return {'created': created, 'linked': linked, 'rows': len(rows)}
