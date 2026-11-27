"""Identidad visual: nombre, lema, logo, icono y paleta (clara y oscura)."""
import re

from flask import url_for

# nav = barra superior, accent = botones/enlaces; contraste ≥ 4.5:1 con blanco (claro) y con el fondo (oscuro)
PALETTES = {
    'pagi': ('PAGI (predeterminada)', {'nav': '#0b1220', 'accent': '#2563eb', 'tint': '#eef2f7'}, {'nav': '#0b1220', 'accent': '#60a5fa', 'tint': '#111b2e'}),
    'acero': ('Azul acero', {'nav': '#12314f', 'accent': '#1d5f9e', 'tint': '#eef3f8'}, {'nav': '#0c1826', 'accent': '#6db3f2', 'tint': '#0e1621'}),
    'petroleo': ('Verde petróleo', {'nav': '#0f3b3f', 'accent': '#0f766e', 'tint': '#eef5f4'}, {'nav': '#0a1d1f', 'accent': '#4fd1c0', 'tint': '#0c1718'}),
    'grafito': ('Grafito', {'nav': '#23272f', 'accent': '#475569', 'tint': '#f1f3f5'}, {'nav': '#111418', 'accent': '#a9b8cb', 'tint': '#121519'}),
    'indigo': ('Índigo', {'nav': '#2a2766', 'accent': '#4f46c9', 'tint': '#f1f1fa'}, {'nav': '#14132e', 'accent': '#a5a0ff', 'tint': '#12121f'}),
    'vino': ('Vino', {'nav': '#4a1526', 'accent': '#a3234a', 'tint': '#f8f1f3'}, {'nav': '#240c14', 'accent': '#f58aa8', 'tint': '#1a1014'}),
    'cobre': ('Cobre industrial', {'nav': '#3d2a1c', 'accent': '#a4500f', 'tint': '#f7f3ee'}, {'nav': '#1c140d', 'accent': '#f0a35e', 'tint': '#171310'}),
}
DEFAULT = 'pagi'          # identidad del producto (PAGI); cada empresa puede elegir otra o la propia

PRODUCT = {'name': 'SAMI', 'full': 'Sistema de Asistencia al Mantenimiento Industrial', 'maker': 'PAGI',
           'maker_full': 'Procesos, Automatización, Gestión e Innovación', 'url': 'https://kawaiidatadev.github.io/pagi/'}


def _rgb(color):
    color = color.lstrip('#')
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def mix(color, other, weight):
    a, b = _rgb(color), _rgb(other)
    return '#%02x%02x%02x' % tuple(round(x * (1 - weight) + y * weight) for x, y in zip(a, b))


def contrast(c1, c2):
    def lum(c):
        v = [x / 255 for x in _rgb(c)]
        v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in v]
        return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]
    hi, lo = sorted((lum(c1), lum(c2)), reverse=True)
    return (hi + .05) / (lo + .05)


def palette():
    """Paleta activa. 'propia' se deriva del color principal, corrigiendo el contraste si hace falta."""
    from app.core.settings_schema import cfg
    from app.models.setting import Setting
    key = Setting.get('ui.palette') or DEFAULT
    if key == 'propia':
        base = cfg('ui.primary_color') or '#1d5f9e'
        if re.fullmatch(r'#[0-9a-fA-F]{6}', base):
            light, dark = base, base
            for _ in range(20):
                if contrast(light, '#ffffff') >= 4.6:
                    break
                light = mix(light, '#000000', .1)
            for _ in range(20):
                if contrast(dark, '#151f29') >= 5.5:
                    break
                dark = mix(dark, '#ffffff', .12)
            return 'propia', {'nav': mix(light, '#0b1522', .55), 'accent': light, 'tint': mix(light, '#ffffff', .94)}, \
                {'nav': mix(light, '#080d13', .86), 'accent': dark, 'tint': mix(light, '#0b1016', .95)}
    if key not in PALETTES:
        key = DEFAULT
    return (key,) + PALETTES[key][1:]


def context():
    """Variables de plantilla: brand_palette, brand_icon, brand_tagline."""
    fallback = {'brand_palette': {'key': DEFAULT, 'light': PALETTES[DEFAULT][1], 'dark': PALETTES[DEFAULT][2]},
                'brand_icon': '/static/favicon.ico', 'brand_tagline': ''}
    try:
        from app.models.setting import Setting
        key, light, dark = palette()
        light, dark = dict(light), dict(dark)
        light['on'], dark['on'] = '#ffffff', '#0b1219'
        for p in (light, dark):
            p['rgb'] = ', '.join(str(x) for x in _rgb(p['accent']))
        light['hover'], dark['hover'] = mix(light['accent'], '#000000', .16), mix(dark['accent'], '#ffffff', .2)
        icon = Setting.get('ui.favicon')
        return {'brand_palette': {'key': key, 'light': light, 'dark': dark},
                'brand_icon': url_for('static', filename=icon) if icon else url_for('static', filename='favicon.ico', v='29'),
                'brand_custom_icon': bool(icon),
                'brand_tagline': Setting.get('company.tagline') or ''}
    except Exception:
        return fallback
