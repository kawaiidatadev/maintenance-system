"""Tiempo operativo mensual de los equipos.

Hay plantas con horómetro, plantas que lo llevan en un Excel (muchas veces en OneDrive o en una carpeta de red) y
plantas que lo anotan en papel. Las tres caben aquí:

* Captura de fin de mes: una tabla con todos los equipos; SAMI propone las horas (turnos, paros por falla de las
  OTs, diferencia del horómetro) y el usuario sólo corrige.
* Excel: se descarga la plantilla ya llenada con los equipos y lo sugerido, se completa y se sube.
* Archivo sincronizado: una ruta a un Excel dentro de OneDrive o de la red; SAMI lo vuelve a leer cuando cambia.

Disponibilidad del mes = horas operativas ÷ (horas programadas − paros planeados).
"""
import calendar
import io
import os
import unicodedata
from datetime import date, datetime, timedelta

from app import db

COLUMNS = [
    ('codigo', 'Código del equipo'), ('periodo', 'Periodo (AAAA-MM)'), ('programadas', 'Horas programadas'),
    ('operativas', 'Horas operativas'), ('paros_planeados', 'Paros planeados (h)'), ('paros_falla', 'Paros por falla (h)'),
    ('horometro_inicio', 'Horómetro al inicio'), ('horometro_fin', 'Horómetro al final'), ('notas', 'Notas'),
]
ALIASES = {
    'codigo': ('codigo', 'código', 'codigo del equipo', 'equipo', 'clave'),
    'periodo': ('periodo', 'periodo (aaaa-mm)', 'mes', 'fecha'),
    'anio': ('año', 'anio', 'ano', 'year'),
    'programadas': ('horas programadas', 'programadas', 'tiempo programado', 'horas disponibles'),
    'operativas': ('horas operativas', 'operativas', 'tiempo operativo', 'horas trabajadas', 'horas de operacion', 'horas de operación'),
    'paros_planeados': ('paros planeados (h)', 'paros planeados', 'paro planeado', 'paros programados'),
    'paros_falla': ('paros por falla (h)', 'paros por falla', 'paro por falla', 'paros no planeados', 'tiempo muerto'),
    'horometro_inicio': ('horómetro al inicio', 'horometro al inicio', 'horometro inicial', 'horómetro inicial', 'lectura inicial'),
    'horometro_fin': ('horómetro al final', 'horometro al final', 'horometro final', 'horómetro final', 'lectura final'),
    'notas': ('notas', 'observaciones', 'comentarios'),
}


def _norm(text):
    text = unicodedata.normalize('NFKD', str(text or '')).encode('ascii', 'ignore').decode().strip().lower()
    return ' '.join(text.split())


_ALIAS_INDEX = {_norm(a): key for key, names in ALIASES.items() for a in names}


def month_bounds(year, month):
    start = datetime(year, month, 1)
    end = datetime(year + (month == 12), 1 if month == 12 else month + 1, 1)
    return start, end


def previous_month(today=None):
    today = today or date.today()
    first = today.replace(day=1) - timedelta(days=1)
    return first.year, first.month


def _setting(key, default):
    try:
        from app.models.setting import Setting
        val = Setting.get(key)
        return float(val) if val not in (None, '') else default
    except Exception:   # noqa: BLE001
        return default


def default_scheduled(equipment, year, month):
    """Horas que el equipo debía trabajar: su horario (horas al día × días a la semana) o el de la planta."""
    days = calendar.monthrange(year, month)[1]
    per_day = equipment.daily_operating_hours or _setting('metodo.operating_hours_day', 24)
    per_week = equipment.operating_days_per_week or _setting('operating.days_per_week', 6)
    return round(per_day * per_week * days / 7.0, 1)


def suggestion(equipment, year, month):
    """Lo que SAMI propone para el mes (el usuario lo corrige si su registro dice otra cosa)."""
    from app.models.equipment_reading import EquipmentReading
    from app.models.work_order import WorkOrder
    start, end = month_bounds(year, month)
    scheduled = default_scheduled(equipment, year, month)
    orders = WorkOrder.query.filter(WorkOrder.equipment_id == equipment.id, WorkOrder.status != 'cancelled').all()
    unplanned = planned = 0.0
    for o in orders:
        when = o.completion_date or o.created_at
        if not when or not (start <= when < end) or not o.downtime_hours:
            continue
        if o.work_type == 'preventive':
            planned += float(o.downtime_hours)
        else:
            unplanned += float(o.downtime_hours)
    readings = EquipmentReading.query.filter(EquipmentReading.equipment_id == equipment.id,
                                             EquipmentReading.reading_date >= start - timedelta(days=3),
                                             EquipmentReading.reading_date < end + timedelta(days=3)) \
        .order_by(EquipmentReading.reading_date).all()
    c0 = readings[0].reading_value if len(readings) > 1 else None
    c1 = readings[-1].reading_value if len(readings) > 1 else None
    operating = (c1 - c0) if c0 is not None and c1 is not None and c1 >= c0 else None
    if operating is None:
        operating = max(0.0, scheduled - planned - unplanned)
        source = 'calculado'
    else:
        source = 'horometro'
    return {'scheduled_hours': scheduled, 'operating_hours': round(operating, 1), 'planned_stop_hours': round(planned, 1),
            'unplanned_stop_hours': round(unplanned, 1), 'counter_start': c0, 'counter_end': c1, 'source': source}


def records(year, month):
    from app.models.measurement import OperatingMonth
    return {r.equipment_id: r for r in OperatingMonth.query.filter_by(year=year, month=month).all()}


def save(equipment_id, year, month, data, source, user_id=None):
    """Crea o actualiza el mes de un equipo. ``data`` usa los nombres de columna del modelo."""
    from app.models.measurement import OperatingMonth
    rec = OperatingMonth.query.filter_by(equipment_id=equipment_id, year=year, month=month).first()
    if rec is None:
        rec = OperatingMonth(equipment_id=equipment_id, year=year, month=month)
        db.session.add(rec)
    for field in ('scheduled_hours', 'operating_hours', 'planned_stop_hours', 'unplanned_stop_hours',
                  'counter_start', 'counter_end', 'notes'):
        if field in data:
            setattr(rec, field, data[field])
    rec.source = source
    rec.captured_by_id = user_id
    rec.captured_at = datetime.utcnow()
    return rec


def _num(value):
    if value in (None, ''):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).replace(',', '.').replace('h', '').strip())
    except ValueError:
        return None


def _period(value, year_value=None):
    if isinstance(value, (datetime, date)):
        return value.year, value.month
    text = str(value or '').strip()
    for sep in ('-', '/', '.'):
        if sep in text:
            a, b = text.split(sep)[:2]
            try:
                a, b = int(a), int(b)
            except ValueError:
                return None
            return (a, b) if a > 12 else (b, a)
    if text.isdigit() and year_value:
        try:
            return int(_num(year_value)), int(text)
        except (TypeError, ValueError):
            return None
    return None


def parse_workbook(stream):
    """Filas del Excel como diccionarios con los nombres internos. Acepta encabezados con otras palabras
    («Horas trabajadas», «Tiempo muerto»…), en cualquier orden y en la primera hoja."""
    import openpyxl
    wb = openpyxl.load_workbook(stream, data_only=True, read_only=True)
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    header_idx, mapping = None, {}
    for i, row in enumerate(rows[:15]):
        found = {}
        for c, cell in enumerate(row):
            key = _ALIAS_INDEX.get(_norm(cell))
            if key and key not in found:
                found[key] = c
        if 'codigo' in found and len(found) >= 3:
            header_idx, mapping = i, found
            break
    if header_idx is None:
        raise ValueError('No se encontró el encabezado: debe haber una columna «Código» y las de horas.')
    out = []
    for row in rows[header_idx + 1:]:
        get = lambda k: row[mapping[k]] if k in mapping and mapping[k] < len(row) else None  # noqa: E731
        code = get('codigo')
        if code in (None, ''):
            continue
        out.append({'codigo': str(code).strip(), 'periodo': _period(get('periodo'), get('anio')),
                    'scheduled_hours': _num(get('programadas')), 'operating_hours': _num(get('operativas')),
                    'planned_stop_hours': _num(get('paros_planeados')), 'unplanned_stop_hours': _num(get('paros_falla')),
                    'counter_start': _num(get('horometro_inicio')), 'counter_end': _num(get('horometro_fin')),
                    'notes': (str(get('notas')).strip() if get('notas') not in (None, '') else None)})
    return out


def import_rows(rows, source, default_period=None, user_id=None):
    """Guarda las filas leídas. Devuelve (guardados, avisos). Lo vacío en el archivo no borra lo ya capturado."""
    from app.models.equipment import Equipment
    by_code = {e.code.strip().upper(): e for e in Equipment.query.all()}
    saved, notes = 0, []
    for i, row in enumerate(rows, start=1):
        eq = by_code.get(row['codigo'].upper())
        period = row.get('periodo') or default_period
        if not eq:
            notes.append(f'Fila {i}: no existe el equipo «{row["codigo"]}».')
            continue
        if not period or not (1 <= period[1] <= 12):
            notes.append(f'Fila {i} ({row["codigo"]}): falta el periodo (AAAA-MM).')
            continue
        data = {k: v for k, v in row.items() if k not in ('codigo', 'periodo') and v is not None}
        if not data:
            continue
        bad = [k for k in ('scheduled_hours', 'operating_hours', 'planned_stop_hours', 'unplanned_stop_hours') if (data.get(k) or 0) < 0]
        days = calendar.monthrange(period[0], period[1])[1]
        if bad or (data.get('operating_hours') or 0) > days * 24 + 0.01:
            notes.append(f'Fila {i} ({row["codigo"]}): horas fuera de rango (negativas o más de {days * 24} h en el mes).')
            continue
        save(eq.id, period[0], period[1], data, source, user_id)
        saved += 1
    db.session.commit()
    return saved, notes


def template_workbook(year, month, equipment):
    """Plantilla de Excel con los equipos y lo que SAMI sugiere; se completa y se vuelve a subir."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f'{year:04d}-{month:02d}'
    ws.append([label for _, label in COLUMNS])
    for cell in ws[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='0B1220')
    current = records(year, month)
    for eq in equipment:
        rec = current.get(eq.id)
        sug = suggestion(eq, year, month) if rec is None else None
        fields = ('scheduled_hours', 'operating_hours', 'planned_stop_hours', 'unplanned_stop_hours', 'counter_start', 'counter_end')
        src = {f: getattr(rec, f) for f in fields} if rec is not None else sug
        ws.append([eq.code, f'{year:04d}-{month:02d}', src.get('scheduled_hours'), src.get('operating_hours'),
                   src.get('planned_stop_hours'), src.get('unplanned_stop_hours'), src.get('counter_start'),
                   src.get('counter_end'), (rec.notes if rec is not None else f'{eq.name}')])
    for col, width in zip('ABCDEFGHI', (16, 12, 14, 14, 14, 14, 14, 14, 34)):
        ws.column_dimensions[col].width = width
    info = wb.create_sheet('Cómo llenarlo')
    for line in ('Una fila por equipo y mes. No cambies los encabezados (puedes cambiar el orden de las columnas).',
                 'Horas programadas: lo que el equipo debía trabajar en el mes (turnos).',
                 'Horas operativas: lo que realmente trabajó. Si lo dejas vacío y pones el horómetro, se calcula.',
                 'Paros planeados: preventivos, falta de programa, limpiezas. Paros por falla: descomposturas.',
                 'Disponibilidad = horas operativas ÷ (programadas − paros planeados).',
                 'Puedes guardar este archivo en OneDrive o en la red y configurar su ruta en SAMI para que se lea solo.'):
        info.append([line])
    info.column_dimensions['A'].width = 110
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


# ---------------------------------------------------------------------------
# Archivo sincronizado (OneDrive, SharePoint sincronizado o carpeta de red)
# ---------------------------------------------------------------------------
def sync_path():
    try:
        from app.models.setting import Setting
        return (Setting.get('operating.sync_path') or '').strip().strip('"')
    except Exception:   # noqa: BLE001
        return ''


def sync_status():
    path = sync_path()
    if not path:
        return {'configured': False}
    from app.models.setting import Setting
    exists = os.path.isfile(path)
    mtime = os.path.getmtime(path) if exists else None
    last = Setting.get('operating.sync_mtime')
    return {'configured': True, 'path': path, 'exists': exists,
            'modified': datetime.fromtimestamp(mtime) if mtime else None,
            'pending': bool(exists and (not last or float(last) < mtime)),
            'last_read': Setting.get('operating.sync_last_read')}


def sync_now(user_id=None, force=False):
    """Lee el archivo configurado si cambió desde la última vez (o siempre con ``force``)."""
    from app.models.setting import Setting
    status = sync_status()
    if not status.get('configured'):
        return None
    if not status['exists']:
        raise FileNotFoundError(f'No se encuentra el archivo {status["path"]}. ¿Está sincronizado OneDrive en esta PC?')
    if not force and not status['pending']:
        return 0, []
    with open(status['path'], 'rb') as fh:
        rows = parse_workbook(io.BytesIO(fh.read()))
    saved, notes = import_rows(rows, 'onedrive', user_id=user_id)
    Setting.set('operating.sync_mtime', str(os.path.getmtime(status['path'])))
    Setting.set('operating.sync_last_read', datetime.now().strftime('%d/%m/%Y %H:%M'))
    return saved, notes


# ---------------------------------------------------------------------------
# Disponibilidad para los indicadores
# ---------------------------------------------------------------------------
def availability_by_equipment(equipment_ids, start, end):
    """{equipo: % disponibilidad} con los meses capturados que caen en el periodo (sólo equipos con registro)."""
    from app.models.measurement import OperatingMonth
    if not equipment_ids:
        return {}
    months = set()
    cur = datetime(start.year, start.month, 1)
    while cur < end:
        months.add((cur.year, cur.month))
        cur = datetime(cur.year + (cur.month == 12), 1 if cur.month == 12 else cur.month + 1, 1)
    acc = {}
    for rec in OperatingMonth.query.filter(OperatingMonth.equipment_id.in_(list(equipment_ids))).all():
        if (rec.year, rec.month) not in months or rec.operating is None or not rec.available_base:
            continue
        op, base = acc.get(rec.equipment_id, (0.0, 0.0))
        acc[rec.equipment_id] = (op + rec.operating, base + rec.available_base)
    return {k: round(min(100.0, 100.0 * op / base), 2) for k, (op, base) in acc.items() if base}


def months_missing(year, month):
    """Equipos activos sin captura del mes (para recordarlo en «Mi trabajo»)."""
    from app.models.equipment import Equipment
    have = set(records(year, month))
    return [e for e in Equipment.query.all() if e.id not in have and (e.status or '').lower() != 'baja']
