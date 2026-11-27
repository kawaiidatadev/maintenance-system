"""Variables de proceso de los equipos: rondas de medición y verificaciones contra un instrumento de referencia.

Dos maneras de vigilar un equipo (las mismas que se llevaban en Excel):

* Ronda: cada cierto tiempo se anotan varias variables del equipo juntas (voltajes, corriente, presión, nivel de
  aceite…) y cada una se compara con su mínimo y máximo. Gráfica de control: valor en el tiempo contra la banda.
* Verificación: durante una corrida (un perfil o receta) se toma, por ejemplo cada minuto, la lectura del equipo y la
  del instrumento patrón; la diferencia debe quedar dentro de la tolerancia (horno contra termómetro, ±5 °C).
"""
import io
import math
import re
import unicodedata
import uuid
from datetime import date, datetime, time, timedelta

from markupsafe import Markup, escape

from app import db

# Plantillas para crear de un golpe las variables típicas de un equipo
# (nombre, grupo, unidad, mínimo, central, máximo, decimales, cada cuántos días)
PRESETS = {
    'compresor': ('Compresor de aire', [
        ('Voltaje de alimentación L1-L2', 'Alimentación eléctrica', 'V', 215, 220, 225, 1, 7),
        ('Voltaje de alimentación L1-L3', 'Alimentación eléctrica', 'V', 215, 220, 225, 1, 7),
        ('Voltaje de alimentación L2-L3', 'Alimentación eléctrica', 'V', 215, 220, 225, 1, 7),
        ('Corriente de alimentación', 'Alimentación eléctrica', 'A', 7, None, 15, 1, 7),
        ('Frecuencia de alimentación', 'Alimentación eléctrica', 'Hz', 59, 60, 61, 1, 7),
        ('Nivel de aceite', 'Mecánico', 'L', 1.2, None, 1.8, 2, 7),
        ('Presión de aire', 'Neumático', 'psi', 80, 100, 120, 0, 7),
        ('Tensión de bandas', 'Mecánico', 'mm', 0.2, None, 1.8, 2, 30),
    ]),
    'horno_zonas': ('Horno (temperatura por zona)', []),          # se arma con el número de zonas
    'aire_acondicionado': ('Aire acondicionado', [
        ('Temperatura de inyección', 'Térmico', '°C', 10, 13, 16, 1, 7),
        ('Temperatura de retorno', 'Térmico', '°C', 20, 23, 26, 1, 7),
        ('Corriente del compresor', 'Alimentación eléctrica', 'A', 5, None, 18, 1, 7),
        ('Presión de succión', 'Refrigeración', 'psi', 60, 70, 80, 0, 30),
    ]),
    'motor': ('Motor eléctrico', [
        ('Corriente de operación', 'Alimentación eléctrica', 'A', 0, None, 20, 1, 7),
        ('Temperatura de carcasa', 'Térmico', '°C', 0, None, 80, 1, 7),
        ('Vibración (velocidad)', 'Mecánico', 'mm/s', 0, None, 4.5, 2, 30),
        ('Aislamiento a tierra', 'Alimentación eléctrica', 'MΩ', 100, None, None, 0, 180),
    ]),
    'ambiente': ('Área (humedad y temperatura)', [
        ('Temperatura ambiente', 'Ambiente', '°C', 18, 22, 26, 1, 1),
        ('Humedad relativa', 'Ambiente', '%', 30, 45, 60, 0, 1),
    ]),
}


def fold(text):
    text = unicodedata.normalize('NFKD', str(text or '')).encode('ascii', 'ignore').decode().strip().lower()
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', text).split())


def _unit_id(code):
    from app.services.units import find
    u = find(code) if code else None
    return u.id if u else None


def create_from_preset(equipment, key, user_id=None, zones=0):
    """Crea las variables de una plantilla en el equipo. Devuelve cuántas se crearon (no duplica nombres)."""
    from app.models.measurement import ProcessVariable
    existing = {fold(v.name) for v in ProcessVariable.query.filter_by(equipment_id=equipment.id)}
    rows = list(PRESETS[key][1])
    if key == 'horno_zonas':
        for z in range(1, max(1, min(int(zones or 0) or 6, 20)) + 1):
            rows.append((f'Temperatura zona {z} superior', 'Zonas del horno', '°C', None, None, None, 0, 1))
            rows.append((f'Temperatura zona {z} inferior', 'Zonas del horno', '°C', None, None, None, 0, 1))
        rows.append(('Velocidad de banda', 'Transporte', 'cm/min', None, None, None, 1, 1))
    made = 0
    for i, (name, group, unit, lo, mid, hi, dec, freq) in enumerate(rows):
        if fold(name) in existing:
            continue
        db.session.add(ProcessVariable(equipment_id=equipment.id, name=name, group_name=group, unit_id=_unit_id(unit), min_value=lo,
                                       target=mid, max_value=hi, decimals=dec, frequency_days=freq, sort_order=i, created_by_id=user_id))
        made += 1
    db.session.commit()
    return made


def new_batch():
    return uuid.uuid4().hex[:16]


def record_round(variables, values, user_id=None, taken_at=None, notes=None, source='manual', batch=None):
    """Guarda una ronda: {variable_id: valor}. Los vacíos («N/A») no se guardan. Devuelve (lecturas, fuera_de_rango)."""
    from app.models.measurement import VariableReading
    batch = batch or new_batch()
    taken_at = taken_at or datetime.utcnow()
    saved, bad = [], []
    for v in variables:
        value = values.get(v.id)
        if value is None:
            continue
        r = VariableReading(variable_id=v.id, value=value, taken_at=taken_at, taken_by_id=user_id, batch=batch,
                            out_of_range=v.out_of_range(value), notes=(notes or None), source=source)
        db.session.add(r)
        saved.append(r)
        if r.out_of_range:
            bad.append((v, value))
    return saved, bad


def record_run(variable, context, rows, user_id=None, started=None, notes=None, source='manual', batch=None):
    """Guarda una corrida de verificación: rows = [(segundos, lectura_equipo, lectura_referencia)]."""
    from app.models.measurement import VariableReading
    batch = batch or new_batch()
    started = started or datetime.utcnow()
    saved, bad = [], []
    for elapsed, value, ref in rows:
        if value is None or ref is None:
            continue
        diff = ref - value
        r = VariableReading(variable_id=variable.id, value=value, reference_value=ref, context=(context or None),
                            elapsed_s=int(elapsed) if elapsed is not None else None,
                            taken_at=started + timedelta(seconds=int(elapsed or 0)), taken_by_id=user_id, batch=batch,
                            out_of_range=variable.out_of_range(diff), notes=notes, source=source)
        db.session.add(r)
        saved.append(r)
        if r.out_of_range:
            bad.append((variable, diff))
    return saved, bad


def stats(readings, variable):
    vals = [r.checked for r in readings if r.checked is not None]
    if not vals:
        return {'n': 0}
    out = sum(1 for r in readings if r.out_of_range)
    return {'n': len(vals), 'avg': sum(vals) / len(vals), 'min': min(vals), 'max': max(vals), 'out': out,
            'ok_pct': round(100.0 * (len(vals) - out) / len(vals), 1)}


def runs(variable, limit=40):
    """Corridas de una verificación (más reciente primero): [{batch, contexto, fecha, n, max_dif, fuera, lecturas}]."""
    from app.models.measurement import VariableReading
    rows = (VariableReading.query.filter_by(variable_id=variable.id).order_by(VariableReading.taken_at.desc()).limit(4000).all())
    groups = {}
    for r in rows:
        g = groups.setdefault(r.batch or r.taken_at.strftime('%Y%m%d'), {'batch': r.batch, 'context': r.context, 'readings': []})
        g['readings'].append(r)
    out = []
    for g in groups.values():
        rs = sorted(g['readings'], key=lambda r: (r.elapsed_s or 0, r.taken_at))
        diffs = [r.difference for r in rs if r.difference is not None]
        g.update({'readings': rs, 'date': rs[0].taken_at, 'n': len(rs), 'out': sum(1 for r in rs if r.out_of_range),
                  'max_abs': max((abs(d) for d in diffs), default=None), 'avg': (sum(diffs) / len(diffs)) if diffs else None})
        out.append(g)
    out.sort(key=lambda g: g['date'], reverse=True)
    return out[:limit]


def due_variables(now=None):
    """Equipos con variables de ronda por medir: {equipo: [variables]}."""
    from app.models.measurement import ProcessVariable
    out = {}
    for v in ProcessVariable.query.filter_by(is_active=True).all():
        if v.mode == 'ronda' and v.is_due(now):
            out.setdefault(v.equipment, []).append(v)
    return out


def recent_out_of_range(days=30, limit=10):
    from app.models.measurement import VariableReading
    since = datetime.utcnow() - timedelta(days=days)
    return (VariableReading.query.filter(VariableReading.out_of_range.is_(True), VariableReading.taken_at >= since)
            .order_by(VariableReading.taken_at.desc()).limit(limit).all())


# ---------------------------------------------------------------------------
# Gráficas (SVG en línea, mismo estilo que los muestreos)
# ---------------------------------------------------------------------------
def _scale(lo, hi, a, b):
    span = (hi - lo) or 1.0
    return lambda v: a + (v - lo) * (b - a) / span


def _f(v, d):
    return f'{v:.{d}f}' if v is not None else '—'


def control_chart(readings, variable, width=640, height=210):
    """Valor en el tiempo contra la banda mínimo–máximo (ronda) o diferencia contra la tolerancia (verificación)."""
    pts = [(r.taken_at, r.checked, r.out_of_range) for r in sorted(readings, key=lambda r: r.taken_at) if r.checked is not None]
    if not pts:
        return Markup('')
    d = variable.decimals if variable.decimals is not None else 1
    lo_lim, hi_lim, mid = variable.min_value, variable.max_value, variable.target
    values = [p[1] for p in pts] + [x for x in (lo_lim, hi_lim, mid) if x is not None]
    lo, hi = min(values), max(values)
    pad = (hi - lo) * 0.12 or 1.0
    lo, hi = lo - pad, hi + pad
    pl, pr, pt, pb = 52, 44, 12, 24
    y = _scale(lo, hi, height - pb, pt)
    t0, t1 = pts[0][0], pts[-1][0]
    span = (t1 - t0).total_seconds() or 1
    x = (lambda t: pl + (t - t0).total_seconds() / span * (width - pl - pr)) if len(pts) > 1 else (lambda t: (width) / 2)
    out = [f'<svg class="smp-chart" viewBox="0 0 {width} {height}" role="img" aria-label="Gráfica de control de {escape(variable.name)}">']
    if lo_lim is not None and hi_lim is not None:
        out.append(f'<rect class="var-band" x="{pl}" y="{y(hi_lim):.1f}" width="{width - pl - pr}" height="{y(lo_lim) - y(hi_lim):.1f}"/>')
    for val, cls, name in ((hi_lim, 'lim', 'Máx'), (mid, 'mid', 'Central'), (lo_lim, 'lim', 'Mín')):
        if val is None:
            continue
        out.append(f'<line class="smp-{cls}" x1="{pl}" x2="{width - pr}" y1="{y(val):.1f}" y2="{y(val):.1f}"/>')
        out.append(f'<text class="smp-lbl" x="{width - pr + 4}" y="{y(val) + 4:.1f}">{name}</text>')
        out.append(f'<text class="smp-axis" x="{pl - 6}" y="{y(val) + 4:.1f}" text-anchor="end">{_f(val, d)}</text>')
    out.append('<polyline class="smp-line" points="' + ' '.join(f'{x(t):.1f},{y(v):.1f}' for t, v, _ in pts) + '"/>')
    for t, v, bad in pts:
        out.append(f'<circle class="smp-pt{" bad" if bad else ""}" cx="{x(t):.1f}" cy="{y(v):.1f}" r="{4 if bad else 2.6}">'
                   f'<title>{t:%d/%m/%Y %H:%M}: {_f(v, d)} {escape(variable.unit_code)}</title></circle>')
    out.append(f'<text class="smp-axis" x="{pl}" y="{height - 6}">{t0:%d/%m/%y}</text>')
    if len(pts) > 1:
        out.append(f'<text class="smp-axis" x="{width - pr}" y="{height - 6}" text-anchor="end">{t1:%d/%m/%y}</text>')
    out.append('</svg>')
    return Markup(''.join(out))


def run_chart(run, variable, width=640, height=230):
    """Corrida de verificación: lectura del equipo y del instrumento contra el tiempo transcurrido."""
    rs = [r for r in run['readings'] if r.reference_value is not None]
    if not rs:
        return Markup('')
    d = variable.decimals if variable.decimals is not None else 1
    xs = [(r.elapsed_s if r.elapsed_s is not None else i * 60) for i, r in enumerate(rs)]
    vals = [r.value for r in rs] + [r.reference_value for r in rs]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.08 or 1.0
    pl, pr, pt, pb = 46, 16, 14, 26
    y = _scale(lo - pad, hi + pad, height - pb, pt)
    x = _scale(min(xs), max(xs) if max(xs) > min(xs) else min(xs) + 1, pl, width - pr)
    out = [f'<svg class="smp-chart" viewBox="0 0 {width} {height}" role="img" aria-label="Corrida de verificación">']
    out.append('<polyline class="var-eq" points="' + ' '.join(f'{x(a):.1f},{y(r.value):.1f}' for a, r in zip(xs, rs)) + '"/>')
    out.append('<polyline class="var-ref" points="' + ' '.join(f'{x(a):.1f},{y(r.reference_value):.1f}' for a, r in zip(xs, rs)) + '"/>')
    for a, r in zip(xs, rs):
        if r.out_of_range:
            out.append(f'<circle class="smp-pt bad" cx="{x(a):.1f}" cy="{y(r.value):.1f}" r="4"><title>{a} s: diferencia {_f(r.difference, d)}</title></circle>')
    for v in (lo, (lo + hi) / 2, hi):
        out.append(f'<text class="smp-axis" x="{pl - 6}" y="{y(v) + 4:.1f}" text-anchor="end">{_f(v, 0)}</text>')
    out.append(f'<text class="smp-axis" x="{pl}" y="{height - 8}">0 s</text>')
    out.append(f'<text class="smp-axis" x="{width - pr}" y="{height - 8}" text-anchor="end">{max(xs)} s</text>')
    out.append(f'<text class="smp-lbl var-eq-t" x="{pl + 6}" y="{pt + 10}">— Equipo</text>')
    out.append(f'<text class="smp-lbl var-ref-t" x="{pl + 86}" y="{pt + 10}">— Referencia</text>')
    out.append('</svg>')
    return Markup(''.join(out))


def runs_history_chart(run_list, variable, width=640, height=170):
    """Diferencia máxima de cada corrida contra la tolerancia (la más vieja a la izquierda)."""
    pts = [(g['date'], g['max_abs'], g['out']) for g in sorted(run_list, key=lambda g: g['date']) if g['max_abs'] is not None]
    if not pts:
        return Markup('')
    tol = max(abs(variable.min_value or 0), abs(variable.max_value or 0)) or None
    top = max([p[1] for p in pts] + ([tol] if tol else [])) * 1.2 or 1
    pl, pr, pt, pb = 40, 50, 12, 24
    y = _scale(0, top, height - pb, pt)
    x = _scale(0, max(len(pts) - 1, 1), pl, width - pr)
    out = [f'<svg class="smp-chart" viewBox="0 0 {width} {height}" role="img" aria-label="Diferencia máxima por corrida">']
    if tol:
        out.append(f'<line class="smp-lim" x1="{pl}" x2="{width - pr}" y1="{y(tol):.1f}" y2="{y(tol):.1f}"/>')
        out.append(f'<text class="smp-lbl" x="{width - pr + 4}" y="{y(tol) + 4:.1f}">±{tol:g}</text>')
    bw = max(6.0, (width - pl - pr) / max(len(pts), 1) * 0.55)
    for i, (t, v, bad) in enumerate(pts):
        cls = 'bad' if bad else ''
        out.append(f'<rect class="var-bar {cls}" x="{x(i) - bw / 2:.1f}" y="{y(v):.1f}" width="{bw:.1f}" height="{y(0) - y(v):.1f}">'
                   f'<title>{t:%d/%m/%Y}: {v:.1f}</title></rect>')
    out.append(f'<text class="smp-axis" x="{pl}" y="{height - 6}">{pts[0][0]:%d/%m/%y}</text>')
    out.append(f'<text class="smp-axis" x="{width - pr}" y="{height - 6}" text-anchor="end">{pts[-1][0]:%d/%m/%y}</text>')
    out.append('</svg>')
    return Markup(''.join(out))


def sparkline(readings, variable, width=120, height=28):
    pts = [r.checked for r in sorted(readings, key=lambda r: r.taken_at) if r.checked is not None][-20:]
    if len(pts) < 2:
        return Markup('')
    lo, hi = min(pts + [x for x in (variable.min_value, variable.max_value) if x is not None]), \
        max(pts + [x for x in (variable.min_value, variable.max_value) if x is not None])
    y = _scale(lo, hi if hi > lo else lo + 1, height - 3, 3)
    x = _scale(0, len(pts) - 1, 2, width - 2)
    return Markup(f'<svg class="var-spark" viewBox="0 0 {width} {height}" aria-hidden="true"><polyline points="'
                  + ' '.join(f'{x(i):.1f},{y(v):.1f}' for i, v in enumerate(pts)) + '"/></svg>')


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------
META = {'fecha de medicion', 'fecha', 'fecha de registro', 'equipo', 'codigo de equipo', 'codigo', 'quien mide', 'quien registra',
        'mantenimiento preventivo frecuencia', 'frecuencia', 'mes', 'ano', 'notas', 'observaciones', 'hora'}


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v or '').strip().replace(',', '.')
    if not s or fold(s) in ('n a', 'na', 'n/a', '-'):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _to_utc(dt):
    """Las fechas de los Excel están en hora local de la planta; en la base se guardan en UTC."""
    try:
        import pytz
        from app.utils import get_timezone
        return get_timezone().localize(dt).astimezone(pytz.UTC).replace(tzinfo=None)
    except Exception:   # noqa: BLE001
        return dt


def _date(v):
    if isinstance(v, datetime):
        return v
    if isinstance(v, date):
        return datetime.combine(v, time(8, 0))
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d/%m/%y'):
        try:
            return datetime.strptime(str(v).strip()[:10], fmt)
        except (ValueError, TypeError):
            continue
    return None


def parse_round_workbook(stream):
    """Formato «Registro de mediciones de equipos»: una fila por ronda con Fecha de medición, Equipo / Código de
    equipo, Quién mide y una columna por variable (N/A = no se midió). Busca la hoja «Registro» o usa la primera."""
    import openpyxl
    wb = openpyxl.load_workbook(stream, data_only=True, read_only=True)
    ws = next((s for s in wb.worksheets if fold(s.title) == 'registro'), wb.worksheets[0])
    rows = list(ws.iter_rows(values_only=True))
    header_idx = next((i for i, r in enumerate(rows[:10]) if any(fold(c).startswith('fecha') for c in r if c)), None)
    if header_idx is None:
        raise ValueError('No se encontró el encabezado (una columna «Fecha de medición»).')
    header = [str(c).strip() if c is not None else '' for c in rows[header_idx]]
    idx = {fold(h): i for i, h in enumerate(header) if h}
    date_col = next((idx[k] for k in ('fecha de medicion', 'fecha') if k in idx), None)
    code_col = next((idx[k] for k in ('codigo de equipo', 'codigo') if k in idx), None)
    name_col = idx.get('equipo')
    who_col = idx.get('quien mide')
    var_cols = [(i, h) for i, h in enumerate(header) if h and fold(h) not in META]
    out = []
    for r in rows[header_idx + 1:]:
        when = _date(r[date_col]) if date_col is not None and date_col < len(r) else None
        if not when:
            continue
        values = {h: _num(r[i]) for i, h in var_cols if i < len(r)}
        values = {h: v for h, v in values.items() if v is not None}
        if not values:
            continue
        out.append({'fecha': when, 'codigo': (str(r[code_col]).strip() if code_col is not None and r[code_col] else ''),
                    'equipo': (str(r[name_col]).strip() if name_col is not None and r[name_col] else ''),
                    'quien': (str(r[who_col]).strip() if who_col is not None and r[who_col] else ''), 'valores': values})
    return out, [h for _, h in var_cols]


def parse_verification_workbook(stream):
    """Formato «Verificación de temperaturas»: Perfil, Fecha, Hora, Tiempo transcurrido (s), Lectura externa
    (referencia) y Lectura del equipo. Devuelve corridas agrupadas por perfil y fecha, y los límites si vienen."""
    import openpyxl
    wb = openpyxl.load_workbook(stream, data_only=True, read_only=True)
    found = None
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(min_row=1, max_row=min(ws.max_row or 2000, 5000), values_only=True))
        for i, r in enumerate(rows[:10]):
            heads = [fold(c) for c in r]
            if any(h.startswith('perfil') or h == 'profile' for h in heads) and any('lectura' in h or 'measur' in h for h in heads):
                found = (rows, i, heads)
                break
        if found:
            break
    if not found:
        raise ValueError('No se encontró una hoja con «Perfil» y las lecturas del equipo y de referencia.')
    rows, hi, heads = found

    def col(*names):
        for n in names:
            for j, h in enumerate(heads):
                if h == n or h.startswith(n):
                    return j
        return None
    c_prof, c_date = col('perfil', 'profile'), col('fecha', 'date')
    c_time, c_elapsed = col('timestamp', 'hora', 'hour'), col('tiempo transcurrido', 'elapsed')
    c_ref = col('lectura externa', 'measurement fluke', 'referencia', 'patron')
    c_eq = col('lectura horno', 'lectura del equipo', 'measuring oven', 'lectura equipo')
    c_lo, c_hi = col('limite inferior'), col('limite superior', 'limite superiro')
    if c_ref is None or c_eq is None:
        raise ValueError('Faltan las columnas de lectura externa (referencia) y lectura del equipo.')
    runs_out, limits = {}, {}
    for r in rows[hi + 1:]:
        prof = r[c_prof] if c_prof is not None and c_prof < len(r) else None
        when = _date(r[c_date]) if c_date is not None and c_date < len(r) else None
        ref, eq = _num(r[c_ref]) if c_ref < len(r) else None, _num(r[c_eq]) if c_eq < len(r) else None
        if prof in (None, '') or when is None or ref is None or eq is None:
            continue
        t = r[c_time] if c_time is not None and c_time < len(r) else None
        start = datetime.combine(when.date(), t) if isinstance(t, time) else when
        elapsed = _num(r[c_elapsed]) if c_elapsed is not None and c_elapsed < len(r) else None
        key = (str(prof).strip(), when.date())
        run = runs_out.setdefault(key, {'context': key[0], 'date': when.date(), 'start': start, 'rows': []})
        run['start'] = min(run['start'], start)
        run['rows'].append((elapsed, eq, ref))
        if c_lo is not None and _num(r[c_lo]) is not None:
            limits['min'] = _num(r[c_lo])
        if c_hi is not None and _num(r[c_hi]) is not None:
            limits['max'] = _num(r[c_hi])
    return sorted(runs_out.values(), key=lambda r: r['start']), limits


def import_rounds(rows, headers, equipment=None, user_id=None, create_missing=True):
    """Importa rondas. Si no se indica el equipo, se busca por el código o el nombre de cada fila."""
    from app.models.equipment import Equipment
    from app.models.measurement import ProcessVariable, VariableReading
    by_code = {e.code.strip().upper(): e for e in Equipment.query.all()}
    by_name = {fold(e.name): e for e in by_code.values()}
    saved, notes, created = 0, [], 0
    seen_batches = set()
    for i, row in enumerate(rows, start=1):
        eq = equipment or by_code.get(row['codigo'].upper()) or by_name.get(fold(row['equipo']))
        if eq is None:
            notes.append(f'Fila {i}: no existe el equipo «{row["codigo"] or row["equipo"]}».')
            continue
        variables = {fold(v.name): v for v in ProcessVariable.query.filter_by(equipment_id=eq.id)}
        chosen, values = [], {}
        for h, val in row['valores'].items():
            v = variables.get(fold(h))
            if v is None and create_missing:
                v = ProcessVariable(equipment_id=eq.id, name=h[:120], group_name='Importadas', decimals=2, frequency_days=7)
                db.session.add(v)
                db.session.flush()
                variables[fold(h)] = v
                created += 1
            if v is None:
                continue
            dup = VariableReading.query.filter_by(variable_id=v.id, taken_at=_to_utc(row['fecha'])).first() if v.id else None
            if dup:
                continue
            chosen.append(v)
            values[v.id] = val
        batch = f'{eq.id}-{row["fecha"]:%Y%m%d%H%M}'
        n, _ = record_round(chosen, values, user_id, _to_utc(row['fecha']), notes=(f'Midió: {row["quien"]}' if row['quien'] else None),
                            source='excel', batch=batch if batch not in seen_batches else None)
        seen_batches.add(batch)
        saved += len(n)
    db.session.commit()
    return saved, created, notes


def import_runs(variable, runs_in, user_id=None):
    from app.models.measurement import VariableReading
    saved = skipped = 0
    for run in runs_in:
        run = dict(run, start=_to_utc(run['start']))
        exists = VariableReading.query.filter(VariableReading.variable_id == variable.id, VariableReading.context == run['context'],
                                              VariableReading.taken_at >= run['start'],
                                              VariableReading.taken_at < run['start'] + timedelta(days=1)).first()
        if exists:
            skipped += 1
            continue
        first = run['rows'][0][0] if run['rows'] and run['rows'][0][0] is not None else 0
        n, _ = record_run(variable, run['context'], run['rows'], user_id, run['start'] - timedelta(seconds=int(first)), source='excel')
        saved += len(n)
    db.session.commit()
    return saved, skipped
