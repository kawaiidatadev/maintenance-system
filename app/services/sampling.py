"""Muestreos con límites: estadística de capacidad (Cp, Cpk, PPM), lectura de valores y gráficas en SVG.

Fórmulas (las mismas de las hojas CP-CPK que se usaban en Excel):
  promedio μ, desviación estándar muestral σ (n − 1)
  Cp  = (LES − LEI) / 6σ                 qué tan ancho es el proceso comparado con la tolerancia
  Cpk = min(LES − μ, μ − LEI) / 3σ       lo mismo, pero castigando que el promedio esté cargado a un lado
  PPM = partes por millón que caerían fuera de los límites con una distribución normal
"""
import math
from statistics import mean, stdev

from markupsafe import Markup, escape

MIN_CPK_OK = 1.33
MIN_CPK_ACCEPTABLE = 1.0


def _phi(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def ordered_limits(lsl, target, usl):
    """Devuelve (LEI, LC, LES, se_invirtieron). En las hojas viejas a veces LES y LEI venían al revés."""
    swapped = False
    if lsl is not None and usl is not None and lsl > usl:
        lsl, usl, swapped = usl, lsl, True
    if target is None and lsl is not None and usl is not None:
        target = (lsl + usl) / 2.0
    return lsl, target, usl, swapped


def stats(values, lsl, target, usl):
    vals = [float(v) for v in values if v is not None]
    lsl, target, usl, _ = ordered_limits(lsl, target, usl)
    out = {'n': len(vals), 'mean': None, 'std': None, 'min': None, 'max': None, 'cp': None, 'cpk': None,
           'ppm': None, 'within_pct': None, 'out_of_spec': 0, 'result': 'sin_datos', 'sigma_level': None}
    if not vals:
        return out
    out['mean'] = mean(vals)
    out['min'], out['max'] = min(vals), max(vals)
    out['out_of_spec'] = sum(1 for v in vals if v < lsl or v > usl)
    if len(vals) < 2:
        return out
    sd = stdev(vals)
    out['std'] = sd
    if sd <= 0:
        # Todas iguales: no hay variación medible; manda si están dentro o fuera
        out['result'] = 'no_capaz' if out['out_of_spec'] else 'sin_datos'
        return out
    mu = out['mean']
    out['cp'] = (usl - lsl) / (6 * sd)
    out['cpk'] = min(usl - mu, mu - lsl) / (3 * sd)
    p_out = _phi((lsl - mu) / sd) + (1 - _phi((usl - mu) / sd))
    out['ppm'] = p_out * 1_000_000
    out['within_pct'] = (1 - p_out) * 100
    out['sigma_level'] = 3 * out['cpk']
    if out['out_of_spec'] or out['cpk'] < MIN_CPK_ACCEPTABLE:
        out['result'] = 'no_capaz'
    elif out['cpk'] < MIN_CPK_OK:
        out['result'] = 'aceptable'
    else:
        out['result'] = 'capaz'
    return out


def _is_int(text):
    return text.strip().lstrip('-').isdigit()


def parse_values(text):
    """Valores pegados desde Excel o escritos a mano: uno por renglón o separados por espacios, comas, «;» o
    tabuladores; acepta coma decimal («0,861»). Si un renglón trae «número de muestra  valor», se toma el valor."""
    values = []
    for line in (text or '').splitlines():
        line = line.strip()
        if not line:
            continue
        if '	' in line:
            cells = [c for c in line.split('	') if c.strip()]
            tokens = cells[-1:] if len(cells) == 2 and _is_int(cells[0]) else cells
        else:
            line = line.replace(';', ' ')
            if ',' in line and ('.' in line or (' ' not in line and line.count(',') > 1)):
                line = line.replace(',', ' ')          # la coma separa valores
            tokens = line.split()
            if len(tokens) == 2 and _is_int(tokens[0]) and not _is_int(tokens[1]):
                tokens = tokens[1:]
        for tok in tokens:
            tok = tok.strip().rstrip(',').replace(',', '.')
            try:
                values.append(float(tok))
            except ValueError:
                continue
    return values


def parse_workbook(stream):
    """Lee un Excel de muestreo (como las hojas «HISTOGRAMA» / «ALTURA» que se usaban): busca LEI, LC y LES junto a
    sus etiquetas y la columna de valores debajo del encabezado «Muestra». Devuelve (valores, límites, avisos)."""
    import openpyxl
    wb = openpyxl.load_workbook(stream, data_only=True, read_only=True)
    ws = wb.worksheets[0]
    rows = [list(r) for r in ws.iter_rows(min_row=1, max_row=min(ws.max_row or 400, 400), values_only=True)]
    limits, notes = {}, []
    labels = {'lsl': ('lei', 'especificacion inferior', 'especificación inferior', 'limite inferior', 'límite inferior', 'lsl'),
              'usl': ('les', 'especificacion superior', 'especificación superior', 'limite superior', 'límite superior', 'usl'),
              'target': ('lc', 'meta', 'nominal', 'limite central', 'límite central')}

    def number_after(row, idx):
        for v in row[idx + 1: idx + 4]:
            if isinstance(v, (int, float)):
                return float(v)
        return None

    header = None
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            if not isinstance(cell, str):
                continue
            text = cell.strip().lower().rstrip(':')
            for key, names in labels.items():
                if key not in limits and text in names:
                    val = number_after(row, c)
                    if val is not None:
                        limits[key] = val
            if header is None and text.startswith('muestra'):
                header = (r, c)
    values = []
    if header:
        r0, c0 = header
        col = c0 + 1
        for row in rows[r0 + 1:]:
            v = row[col] if col < len(row) else None
            if isinstance(v, (int, float)):
                values.append(float(v))
            elif values and v in (None, ''):
                break
    if not values:
        # Sin encabezado: la primera columna con 5 o más números seguidos
        width = max((len(r) for r in rows), default=0)
        for c in range(width):
            run = []
            for row in rows:
                v = row[c] if c < len(row) else None
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    run.append(float(v))
                elif len(run) >= 5:
                    break
                else:
                    run = []
            if len(run) >= 5 and not all(float(x).is_integer() and x == i + 1 for i, x in enumerate(run)):
                values = run
                break
    if limits.get('lsl') is not None and limits.get('usl') is not None and limits['lsl'] > limits['usl']:
        notes.append('En el archivo el límite inferior era mayor que el superior; se acomodaron al revés.')
    return values, limits, notes


# ---------------------------------------------------------------------------
# Gráficas (SVG en línea; usan los colores del tema y se imprimen bien)
# ---------------------------------------------------------------------------
def _fmt(v, d=3):
    return f'{v:.{d}f}' if v is not None else '—'


def _scale(lo, hi, a, b):
    span = (hi - lo) or 1.0
    return lambda v: a + (v - lo) * (b - a) / span


def run_chart(values, lsl, target, usl, decimals=3, width=640, height=240):
    """Valores en el orden en que se tomaron, con las líneas de LEI, LC y LES."""
    if not values:
        return Markup('')
    lsl, target, usl, _ = ordered_limits(lsl, target, usl)
    pad_l, pad_r, pad_t, pad_b = 58, 46, 14, 28
    lo = min(values + [lsl]); hi = max(values + [usl])
    margin = (hi - lo) * 0.12 or 0.01
    lo, hi = lo - margin, hi + margin
    y = _scale(lo, hi, height - pad_b, pad_t)
    n = len(values)
    x = _scale(1, max(n, 2), pad_l, width - pad_r)
    parts = [f'<svg class="smp-chart" viewBox="0 0 {width} {height}" role="img" aria-label="Gráfica de valores contra límites">']
    for val, cls, name in ((usl, 'lim', 'LES'), (target, 'mid', 'LC'), (lsl, 'lim', 'LEI')):
        if val is None:
            continue
        yy = y(val)
        parts.append(f'<line class="smp-{cls}" x1="{pad_l}" x2="{width - pad_r}" y1="{yy:.1f}" y2="{yy:.1f}"/>')
        parts.append(f'<text class="smp-lbl" x="{width - pad_r + 4}" y="{yy + 4:.1f}">{name}</text>')
        parts.append(f'<text class="smp-axis" x="{pad_l - 6}" y="{yy + 4:.1f}" text-anchor="end">{_fmt(val, decimals)}</text>')
    pts = ' '.join(f'{x(i + 1):.1f},{y(v):.1f}' for i, v in enumerate(values))
    parts.append(f'<polyline class="smp-line" points="{pts}"/>')
    for i, v in enumerate(values):
        bad = v < lsl or v > usl
        parts.append(f'<circle class="smp-pt{" bad" if bad else ""}" cx="{x(i + 1):.1f}" cy="{y(v):.1f}" r="{4 if bad else 3}">'
                     f'<title>Muestra {i + 1}: {_fmt(v, decimals)}</title></circle>')
    step = max(1, n // 10)
    for i in range(0, n, step):
        parts.append(f'<text class="smp-axis" x="{x(i + 1):.1f}" y="{height - 8}" text-anchor="middle">{i + 1}</text>')
    parts.append('</svg>')
    return Markup(''.join(parts))


def histogram(values, lsl, target, usl, decimals=3, width=640, height=240, bins=None):
    """Histograma con la curva normal del proceso y los límites: si la campana se sale de LEI–LES, no es capaz."""
    if len(values) < 2:
        return Markup('')
    lsl, target, usl, _ = ordered_limits(lsl, target, usl)
    mu, sd = mean(values), stdev(values)
    pad_l, pad_r, pad_t, pad_b = 40, 20, 18, 30
    lo = min(values + [lsl, mu - 3.5 * sd if sd else lsl]); hi = max(values + [usl, mu + 3.5 * sd if sd else usl])
    span = hi - lo or 0.01
    lo, hi = lo - span * 0.04, hi + span * 0.04
    x = _scale(lo, hi, pad_l, width - pad_r)
    k = bins or max(6, min(14, int(math.sqrt(len(values)) * 2)))
    vlo, vhi = min(values), max(values)
    w = ((vhi - vlo) / k) or (span / 20)
    counts = [0] * k
    for v in values:
        i = min(k - 1, int((v - vlo) / w)) if w else 0
        counts[i] += 1
    top = max(counts) or 1
    curve_peak = len(values) * w / (sd * math.sqrt(2 * math.pi)) if sd else 0
    ymax = max(top, curve_peak) * 1.15
    y = _scale(0, ymax, height - pad_b, pad_t)
    parts = [f'<svg class="smp-chart" viewBox="0 0 {width} {height}" role="img" aria-label="Histograma de las muestras">']
    for i, c in enumerate(counts):
        x0, x1 = x(vlo + i * w), x(vlo + (i + 1) * w)
        if c:
            parts.append(f'<rect class="smp-bar" x="{x0 + 1:.1f}" y="{y(c):.1f}" width="{max(1.0, x1 - x0 - 2):.1f}" height="{y(0) - y(c):.1f}">'
                         f'<title>{_fmt(vlo + i * w, decimals)} – {_fmt(vlo + (i + 1) * w, decimals)}: {c}</title></rect>')
    if sd:
        pts = []
        for j in range(81):
            xv = lo + (hi - lo) * j / 80
            dens = len(values) * w * math.exp(-0.5 * ((xv - mu) / sd) ** 2) / (sd * math.sqrt(2 * math.pi))
            pts.append(f'{x(xv):.1f},{y(dens):.1f}')
        parts.append(f'<polyline class="smp-curve" points="{" ".join(pts)}"/>')
    for val, cls, name in ((lsl, 'lim', 'LEI'), (target, 'mid', 'LC'), (usl, 'lim', 'LES')):
        if val is None:
            continue
        xx = x(val)
        parts.append(f'<line class="smp-{cls}" x1="{xx:.1f}" x2="{xx:.1f}" y1="{pad_t - 6}" y2="{height - pad_b}"/>')
        parts.append(f'<text class="smp-lbl" x="{xx:.1f}" y="{pad_t - 8 + 6}" text-anchor="middle">{name}</text>')
        parts.append(f'<text class="smp-axis" x="{xx:.1f}" y="{height - 10}" text-anchor="middle">{_fmt(val, decimals)}</text>')
    parts.append(f'<line class="smp-base" x1="{pad_l}" x2="{width - pad_r}" y1="{y(0):.1f}" y2="{y(0):.1f}"/>')
    parts.append('</svg>')
    return Markup(''.join(parts))


def cpk_trend(studies, width=640, height=170):
    """Cpk de cada toma (más vieja a la izquierda) contra las líneas de 1.00 y 1.33."""
    points = [(s.taken_at, s.cpk) for s in sorted(studies, key=lambda s: s.taken_at) if s.cpk is not None]
    if not points:
        return Markup('')
    pad_l, pad_r, pad_t, pad_b = 40, 46, 12, 26
    vals = [p[1] for p in points]
    lo, hi = min(vals + [0.8]), max(vals + [1.6])
    y = _scale(lo - 0.1, hi + 0.1, height - pad_b, pad_t)
    x = _scale(0, max(len(points) - 1, 1), pad_l, width - pad_r)
    parts = [f'<svg class="smp-chart" viewBox="0 0 {width} {height}" role="img" aria-label="Tendencia del Cpk">']
    for val, cls, name in ((1.33, 'mid', '1.33'), (1.0, 'lim', '1.00')):
        parts.append(f'<line class="smp-{cls}" x1="{pad_l}" x2="{width - pad_r}" y1="{y(val):.1f}" y2="{y(val):.1f}"/>')
        parts.append(f'<text class="smp-lbl" x="{width - pad_r + 4}" y="{y(val) + 4:.1f}">{name}</text>')
    pts = ' '.join(f'{x(i):.1f},{y(v):.1f}' for i, (_, v) in enumerate(points))
    parts.append(f'<polyline class="smp-line" points="{pts}"/>')
    for i, (when, v) in enumerate(points):
        cls = 'bad' if v < MIN_CPK_ACCEPTABLE else ('warn' if v < MIN_CPK_OK else '')
        parts.append(f'<circle class="smp-pt {cls}" cx="{x(i):.1f}" cy="{y(v):.1f}" r="3.5"><title>{escape(when.strftime("%d/%m/%Y"))}: Cpk {v:.2f}</title></circle>')
    if len(points) > 1:
        for i in (0, len(points) - 1):
            parts.append(f'<text class="smp-axis" x="{x(i):.1f}" y="{height - 8}" text-anchor="middle">{points[i][0]:%d/%m/%y}</text>')
    parts.append('</svg>')
    return Markup(''.join(parts))
