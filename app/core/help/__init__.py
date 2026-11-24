"""Ayuda en pantalla: explicación de cada pantalla, campo, menú y término."""
from fnmatch import fnmatchcase
from functools import lru_cache

from app.core.help.fields import FIELDS
from app.core.help.pages import AREAS, GLOSSARY, GROUPS, PAGES


def _find(scope, name):
    table = FIELDS.get(scope)
    if not table:
        return None
    if name in table:
        return table[name]
    best = None
    for pattern, text in table.items():
        if '*' in pattern and fnmatchcase(name, pattern) and (best is None or len(pattern) > len(best[0])):
            best = (pattern, text)
    return best[1] if best else None


@lru_cache(maxsize=4096)
def field_help(endpoint, name):
    """Descripción de un campo en una pantalla (pantalla → módulo → general)."""
    from app.core.settings_schema import FIELDS as SETTINGS
    blueprint = (endpoint or '').split('.')[0]
    if blueprint == 'config' and name in SETTINGS and SETTINGS[name].help:
        return SETTINGS[name].help
    return _find(endpoint, name) or _find(blueprint, name) or _find('*', name)


def page_help(endpoint):
    if endpoint in PAGES:
        return PAGES[endpoint]
    return PAGES.get(f'{(endpoint or "").split(".")[0]}.*')


def for_screen(endpoint):
    """Lo que necesita el navegador para explicar los campos de esta pantalla."""
    blueprint = (endpoint or '').split('.')[0]
    merged = {}
    for scope in ('*', blueprint, endpoint):
        merged.update(FIELDS.get(scope) or {})
    if blueprint == 'config':
        from app.core.settings_schema import FIELDS as SETTINGS
        merged.update({k: f.help for k, f in SETTINGS.items() if f.help})
    # El panel de gestión integral y el de aprobación aparecen en fichas de otros módulos
    for extra in ('metodo', 'workflows', 'external_services'):
        if blueprint in ('work_orders', 'incidents', 'equipment', 'spare_parts', 'external_services') and extra != blueprint:
            for k, v in (FIELDS.get(extra) or {}).items():
                if k not in (FIELDS.get(blueprint) or {}) and k not in FIELDS['*']:
                    merged.setdefault(k, v)
    return merged


def menu_help(item_endpoint, label):
    if label in GROUPS:
        return GROUPS[label]
    page = page_help(item_endpoint)
    return page[0] if page else ''


__all__ = ['AREAS', 'FIELDS', 'GLOSSARY', 'GROUPS', 'PAGES', 'field_help', 'for_screen', 'menu_help', 'page_help']
