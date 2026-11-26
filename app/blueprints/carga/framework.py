"""Carga masiva desde Excel: plantilla → vista previa con errores por fila → respaldo → aplicar.

Reglas (iguales para todos los catálogos):
* La primera hoja tiene una fila de encabezados; las columnas se reconocen por su nombre (con o sin acentos,
  con o sin el «*» de obligatorio) y el orden no importa.
* Si el código ya existe, la fila ACTUALIZA ese registro; si no, lo CREA. Nunca se borra nada.
* Celda vacía = ese dato no cambia. Para dejar un dato en blanco a propósito escribe un guion «-».
* Las relaciones se escriben con el código del otro registro (p. ej. «Código del padre»). Pueden apuntar a
  registros que ya existen o a filas del mismo archivo.
* Antes de aplicar se hace un respaldo automático de la base.
"""
import datetime as dt
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable, Optional

from app.core.data_quality import capitalize_first, clean_text, format_code, format_money

CLEAR = '-'


def norm(text):
    """Texto comparable: minúsculas, sin acentos, sin espacios repetidos."""
    text = unicodedata.normalize('NFKD', str(text or '')).encode('ascii', 'ignore').decode()
    return re.sub(r'[\s_]+', ' ', text.replace('*', '')).strip().lower()


@dataclass
class Col:
    name: str                      # nombre interno (también vale como encabezado)
    label: str                     # encabezado de la plantilla
    kind: str = 'text'             # text | longtext | code | int | num | money | date | bool | choice | multi | ref
    required: bool = False
    choices: object = None         # [(valor, etiqueta)] o función que los devuelve
    ref: Optional[str] = None      # clave del catálogo al que apunta (para kind='ref')
    help: str = ''
    example: object = ''
    width: int = 16
    max_len: Optional[int] = None

    def options(self):
        values = self.choices() if callable(self.choices) else (self.choices or [])
        return [tuple(x) if isinstance(x, (list, tuple)) else (x, x) for x in values]


@dataclass
class RowResult:
    line: int
    key: str = ''
    action: str = ''               # nuevo | actualizar | error
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    data: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict)


class Importer:
    """Un catálogo que se puede cargar desde Excel. Las subclases definen columnas y cómo guardar una fila."""
    key = ''
    title = ''
    icon = 'fa-file-excel'
    module = ''
    description = ''
    columns: list = []
    key_cols: tuple = ('codigo',)
    list_endpoint = None           # pantalla del listado (para volver)
    self_ref = None                # columna que apunta a otra fila del mismo catálogo (se aplica en 2.ª pasada)
    limit_entity = None            # límite de licencia (LicenseService) para altas
    notes: list = []

    # --- a implementar ---------------------------------------------------------------------------------
    def find(self, key):
        raise NotImplementedError

    def save(self, obj, data, ctx):
        """Crea (obj None) o actualiza. Devuelve el objeto. Sólo vienen las columnas con valor."""
        raise NotImplementedError

    def export_rows(self):
        return []

    def ref_exists(self, ref, value):
        return ref_exists(ref, value)

    def link_self(self, obj, target):
        raise NotImplementedError

    def extra_checks(self, data, existing, result):
        """Validaciones propias del catálogo (agregar a result.errors / result.warnings)."""

    # --- utilidades comunes ----------------------------------------------------------------------------
    def column(self, name):
        return next(c for c in self.columns if c.name == name)

    def key_of(self, data):
        return ' · '.join(str(data.get(k) or '') for k in self.key_cols)


# Registro de catálogos y búsquedas por código (para relaciones)
REGISTRY = {}
REF_LOOKUPS = {}


def register(cls):
    REGISTRY[cls.key] = cls()
    return cls


def ref_lookup(name):
    def deco(fn):
        REF_LOOKUPS[name] = fn
        return fn
    return deco


def ref_exists(ref, value):
    fn = REF_LOOKUPS.get(ref)
    return bool(fn and fn(value) is not None)


def resolve(ref, value):
    fn = REF_LOOKUPS.get(ref)
    return fn(value) if fn else None


# ---------------------------------------------------------------------------------------------------------
# Conversión de valores
# ---------------------------------------------------------------------------------------------------------
_TRUE = {'si', 'sí', 's', 'x', '1', 'true', 'verdadero', 'yes', 'y'}
_FALSE = {'no', 'n', '0', 'false', 'falso'}


def _parse_date(value):
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    text = clean_text(str(value))
    for fmt in ('%d/%m/%Y', '%d-%m-%Y', '%Y-%m-%d', '%d/%m/%y', '%Y/%m/%d', '%d.%m.%Y'):
        try:
            return dt.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError('fecha no válida (usa dd/mm/aaaa)')


def _parse_number(value, integer=False):
    if isinstance(value, bool):
        raise ValueError('número no válido')
    if isinstance(value, (int, float)):
        number = value
    else:
        text = format_money(str(value)).replace(' ', '')
        if re.fullmatch(r'-?\d+,\d+', text):     # coma decimal
            text = text.replace(',', '.')
        try:
            number = float(text)
        except ValueError:
            raise ValueError('número no válido') from None
    if integer:
        if float(number) != int(float(number)):
            raise ValueError('debe ser un número entero')
        return int(float(number))
    return float(number)


def _match_choice(col, value):
    wanted = norm(value)
    for v, label in col.options():
        if wanted in (norm(v), norm(label)):
            return v
    raise ValueError('valor no válido; opciones: ' + ', '.join(str(l) for _, l in col.options()[:12]))


def convert(col, value):
    """Valor de la celda → valor Python ya con formato. Devuelve (valor, aviso). Lanza ValueError si no sirve."""
    if isinstance(value, str) and value.strip() == CLEAR:
        if col.required:
            raise ValueError('es obligatorio y no se puede dejar en blanco')
        return None, ''
    kind = col.kind
    if kind in ('text', 'longtext'):
        text = clean_text(str(value), multiline=kind == 'longtext')
        fixed = capitalize_first(text) if kind == 'text' else text
        if col.max_len and len(fixed) > col.max_len:
            return fixed[:col.max_len], f'se recortó a {col.max_len} caracteres'
        return fixed, ''
    if kind in ('code', 'ref'):
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        text = format_code(str(value))
        if col.max_len and len(text) > col.max_len:
            raise ValueError(f'máximo {col.max_len} caracteres')
        return text, ''
    if kind == 'int':
        return _parse_number(value, integer=True), ''
    if kind in ('num', 'money'):
        number = _parse_number(value)
        if number < 0:
            raise ValueError('no puede ser negativo')
        return number, ''
    if kind == 'date':
        return _parse_date(value), ''
    if kind == 'bool':
        if isinstance(value, bool):
            return value, ''
        text = norm(value)
        if text in _TRUE:
            return True, ''
        if text in _FALSE:
            return False, ''
        raise ValueError('escribe Sí o No')
    if kind == 'choice':
        return _match_choice(col, value), ''
    if kind == 'multi':
        parts = [p for p in re.split(r'[,;|]', str(value)) if p.strip()]
        return [_match_choice(col, p) for p in parts], ''
    raise ValueError(f'tipo de columna desconocido: {kind}')


# ---------------------------------------------------------------------------------------------------------
# Lectura y validación
# ---------------------------------------------------------------------------------------------------------
def read_rows(importer, stream):
    """Devuelve (lista de (n.º de fila, {columna: valor}), columnas reconocidas, columnas ignoradas)."""
    from openpyxl import load_workbook
    wb = load_workbook(stream, data_only=True, read_only=True)
    ws = wb.worksheets[0]
    rows = ws.iter_rows(values_only=True)
    try:
        header = next(rows)
    except StopIteration:
        return [], [], []
    by_name = {}
    for col in importer.columns:
        by_name[norm(col.name)] = col.name
        by_name[norm(col.label)] = col.name
    mapping, ignored = {}, []
    for index, title in enumerate(header):
        if title in (None, ''):
            continue
        name = by_name.get(norm(title))
        if name:
            mapping[index] = name
        else:
            ignored.append(str(title))
    out = []
    for line, values in enumerate(rows, start=2):
        record = {}
        for index, name in mapping.items():
            value = values[index] if index < len(values) else None
            if value is None or (isinstance(value, str) and not value.strip()):
                continue
            record[name] = value
        if record:
            out.append((line, record))
    wb.close()
    return out, sorted(set(mapping.values()), key=[c.name for c in importer.columns].index), ignored


def validate(importer, stream):
    """Vista previa: convierte cada fila, detecta errores y decide si crea o actualiza. No toca la base."""
    rows, recognized, ignored = read_rows(importer, stream)
    missing = [c.label for c in importer.columns if c.required and c.name not in recognized]
    results = []
    seen = {}
    for line, raw in rows:
        res = RowResult(line=line, raw=raw)
        for col in importer.columns:
            if col.name not in raw:
                continue
            try:
                value, warn = convert(col, raw[col.name])
            except (ValueError, TypeError) as exc:
                res.errors.append(f'«{col.label}»: {exc}')
                continue
            res.data[col.name] = value
            if warn:
                res.warnings.append(f'«{col.label}»: {warn}')
        key_values = [res.data.get(k) for k in importer.key_cols]
        res.key = importer.key_of(res.data)
        if any(v in (None, '') for v in key_values):
            res.errors.append('Falta ' + ' y '.join(f'«{importer.column(k).label}»' for k in importer.key_cols))
        else:
            dup_key = tuple(norm(v) for v in key_values)
            if dup_key in seen:
                res.errors.append(f'Repetido en el archivo (también en la fila {seen[dup_key]})')
            else:
                seen[dup_key] = line
        existing = importer.find(tuple(key_values) if len(key_values) > 1 else key_values[0]) \
            if not res.errors else None
        res.action = 'actualizar' if existing is not None else 'nuevo'
        if existing is None:
            for col in importer.columns:
                if col.required and res.data.get(col.name) in (None, '', []) and col.name not in importer.key_cols:
                    res.errors.append(f'«{col.label}» es obligatorio para registros nuevos')
        importer.extra_checks(res.data, existing, res)
        results.append(res)
    _check_refs(importer, results)
    for res in results:
        if res.errors:
            res.action = 'error'
    if importer.limit_entity:
        _check_limit(importer, results)
    return {'rows': results, 'recognized': recognized, 'ignored': ignored, 'missing': missing,
            'counts': {a: sum(1 for r in results if r.action == a) for a in ('nuevo', 'actualizar', 'error')}}


def _check_refs(importer, results):
    """Relaciones: deben existir en la base o en una fila válida del archivo. Se repite hasta estabilizar
    (si una fila falla, las que dependían de ella también). Se revisan también las filas con otros errores
    para mostrar todos los problemas de una vez."""
    ref_cols = [c for c in importer.columns if c.kind == 'ref']
    if not ref_cols:
        return
    own_errors = {id(r): bool(r.errors) for r in results}
    pending = {id(r): [] for r in results}
    changed = True
    while changed:
        changed = False
        valid_keys = set()
        if len(importer.key_cols) == 1:
            valid_keys = {norm(r.data.get(importer.key_cols[0])) for r in results
                          if not own_errors[id(r)] and not pending[id(r)]}
        for res in results:
            problems = []
            for col in ref_cols:
                value = res.data.get(col.name)
                if value in (None, ''):
                    continue
                if col.ref == importer.key and norm(value) == norm(res.data.get(importer.key_cols[0])):
                    problems.append(f'«{col.label}»: no puede apuntar a sí mismo')
                elif importer.ref_exists(col.ref, value):
                    continue
                elif col.ref == importer.key and norm(value) in valid_keys:
                    continue
                else:
                    problems.append(f'«{col.label}»: no existe «{value}»')
            if problems != pending[id(res)]:
                pending[id(res)] = problems
                changed = True
    for res in results:
        res.errors.extend(pending[id(res)])


def _check_limit(importer, results):
    from app.services.license_service import LicenseService
    remaining = LicenseService.get_remaining(importer.limit_entity)
    news = [r for r in results if r.action == 'nuevo']
    if remaining != float('inf') and len(news) > remaining:
        for res in news[int(remaining):]:
            res.errors.append(f'Tu licencia sólo permite {int(remaining)} registros nuevos más')
            res.action = 'error'


def apply(importer, preview, ctx):
    """Guarda las filas válidas en una sola transacción. Devuelve (creados, actualizados)."""
    from app import db
    created = updated = 0
    saved = []
    try:
        for res in preview['rows']:
            if res.action not in ('nuevo', 'actualizar'):
                continue
            key = tuple(res.data[k] for k in importer.key_cols)
            obj = importer.find(key if len(key) > 1 else key[0])
            obj = importer.save(obj, {k: v for k, v in res.data.items() if k != importer.self_ref}, ctx)
            db.session.flush()
            saved.append((res, obj))
            created += res.action == 'nuevo'
            updated += res.action == 'actualizar'
        if importer.self_ref:
            for res, obj in saved:
                if importer.self_ref in res.data:
                    value = res.data[importer.self_ref]
                    importer.link_self(obj, importer.find(value) if value else None)
            db.session.flush()
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    if importer.limit_entity and created:
        from app.services.license_service import LicenseService
        for _ in range(created):
            LicenseService.increment_count(importer.limit_entity)
    for task in ctx.get('after', []):      # p. ej. movimientos de stock inicial (usan su propia transacción)
        task()
    db.session.commit()
    return created, updated


# ---------------------------------------------------------------------------------------------------------
# Plantilla de Excel
# ---------------------------------------------------------------------------------------------------------
def build_template(importer, with_data=False):
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = importer.title[:31]
    lists = wb.create_sheet('Listas')
    head_fill = PatternFill('solid', fgColor='1F4E78')
    req_fill = PatternFill('solid', fgColor='9C2A2A')
    list_col = 0
    for index, col in enumerate(importer.columns, start=1):
        letter = get_column_letter(index)
        cell = ws.cell(row=1, column=index, value=col.label + (' *' if col.required else ''))
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = req_fill if col.required else head_fill
        cell.alignment = Alignment(wrap_text=True, vertical='center')
        tip = col.help or ''
        if col.kind == 'date':
            tip += ('\n' if tip else '') + 'Fecha: dd/mm/aaaa.'
        if col.kind == 'bool':
            tip += ('\n' if tip else '') + 'Sí / No.'
        if col.kind == 'multi':
            tip += ('\n' if tip else '') + 'Varias opciones separadas por coma.'
        if col.kind == 'ref':
            tip += ('\n' if tip else '') + 'Código de un registro existente o de otra fila de este archivo.'
        if tip:
            cell.comment = Comment(tip, 'SAMI')
        ws.column_dimensions[letter].width = col.width
        values = []
        if col.kind in ('choice', 'multi'):
            values = [label for _, label in col.options()]
        elif col.kind == 'ref':
            fn = REF_LIST.get(col.ref)
            values = fn() if fn else []
        if values:
            list_col += 1
            list_letter = get_column_letter(list_col)
            lists.cell(row=1, column=list_col, value=col.label).font = Font(bold=True)
            for r, value in enumerate(values, start=2):
                lists.cell(row=r, column=list_col, value=value)
            lists.column_dimensions[list_letter].width = max(14, min(40, max(len(str(v)) for v in values) + 2))
            if col.kind != 'multi':
                dv = DataValidation(type='list', formula1=f"=Listas!${list_letter}$2:${list_letter}${len(values) + 1}",
                                    allow_blank=True)
                # Relaciones: aviso (no bloqueo) para permitir códigos que se crean en el mismo archivo
                dv.errorStyle = 'warning' if col.kind == 'ref' else 'stop'
                dv.error = 'Elige un valor de la lista.' if col.kind != 'ref' else 'Ese código no está en la lista; ' \
                    'sólo es válido si lo das de alta en otra fila de este archivo.'
                dv.errorTitle = col.label
                ws.add_data_validation(dv)
                dv.add(f'{letter}2:{letter}2000')
    ws.freeze_panes = 'B2'
    ws.row_dimensions[1].height = 32
    if with_data:
        for record in importer.export_rows():
            ws.append([_cell(record.get(c.name)) for c in importer.columns])
    if list_col == 0:
        wb.remove(lists)
    notes = wb.create_sheet('Instrucciones')
    notes.column_dimensions['A'].width = 110
    lines = [f'Carga masiva: {importer.title}', '',
             'Cómo llenar:',
             '• Una fila por registro. Las columnas en rojo (*) son obligatorias para registros nuevos.',
             '• Si el código ya existe, la fila actualiza ese registro; si no existe, lo crea. Nada se borra.',
             '• Celda vacía = ese dato no cambia. Para borrar un dato escribe un guion: -',
             '• Pasa el mouse por cada encabezado para ver qué va ahí. Las listas desplegables vienen de la hoja «Listas».',
             '• Fechas en formato dd/mm/aaaa. Sí / No en las casillas de verdadero o falso.',
             '• Al subir el archivo verás una vista previa con los errores por fila antes de guardar nada.',
             '• Antes de guardar, SAMI hace un respaldo automático de la base.']
    lines += [''] + list(importer.notes) if importer.notes else []
    lines += ['', 'Ejemplo de una fila:']
    for line in lines:
        notes.append([line])
    notes['A1'].font = Font(bold=True, size=13)
    for c in importer.columns:
        if c.example not in ('', None):
            notes.append([f'   {c.label}: {c.example}'])
    return wb


def _cell(value):
    if isinstance(value, (list, tuple)):
        return ', '.join(str(v) for v in value)
    if isinstance(value, bool):
        return 'Sí' if value else 'No'
    return value


REF_LIST = {}


def ref_list(name):
    def deco(fn):
        REF_LIST[name] = fn
        return fn
    return deco
