"""Inventario de campos visibles de los formularios (para la ayuda en pantalla y su prueba de cobertura).

Uso: python tools/field_inventory.py  → imprime plantilla, campo, etiqueta y si ya trae texto de ayuda.
"""
import os
import re

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app', 'templates')
TAG = re.compile(r'<(input|select|textarea)\b((?:[^>"\']|"[^"]*"|\'[^\']*\'|\{\{.*?\}\}|\{%.*?%\})*)>', re.S | re.I)
SKIP_TYPES = {'hidden', 'submit', 'button', 'reset', 'image'}
SKIP_DIRS = {'email'}


def attr(attrs, name):
    m = re.search(r'(?<![\w-])' + name + r'\s*=\s*("([^"]*)"|\'([^\']*)\')', attrs, re.S)
    return (m.group(2) if m.group(2) is not None else m.group(3)).strip() if m else ''


def normalize(name):
    """Nombres con partes dinámicas: 'm_{{ id }}' → 'm_*'."""
    name = re.sub(r'\{\{.*?\}\}|\{%.*?%\}', '*', name, flags=re.S)
    return re.sub(r'\*+', '*', name).replace('[]', '')


def label_for(text, pos, attrs):
    before = re.sub(r'\{%.*?%\}|\{#.*?#\}', ' ', text[max(0, pos - 500):pos], flags=re.S)
    labels = re.findall(r'<label[^>]*>(.*?)(?:</label>|$)', before, re.S)
    label = labels[-1] if labels else ''
    after = re.search(r'^[^<]*<label[^>]*>(.*?)</label>', text[pos + len(attrs):pos + len(attrs) + 400], re.S)
    if attr(attrs, 'type') in ('checkbox', 'radio') and after:
        label = after.group(1)
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>|\{\{.*?\}\}', ' ', label)).strip()[:70] or attr(attrs, 'placeholder')[:60] or attr(attrs, 'aria-label')[:60]


def collect():
    rows = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            if not f.endswith('.html'):
                continue
            rel = os.path.relpath(os.path.join(base, f), ROOT).replace('\\', '/')
            text = open(os.path.join(base, f), encoding='utf-8', errors='replace').read()
            seen = set()
            for m in TAG.finditer(text):
                tag, attrs = m.group(1).lower(), m.group(2)
                kind = attr(attrs, 'type').lower() if tag == 'input' else tag
                name = normalize(attr(attrs, 'name'))
                if not name or kind in SKIP_TYPES or name in seen or name == '*':
                    continue
                seen.add(name)
                rows.append((rel, name, kind or 'text', label_for(text, m.start(), attrs)))
    return rows


if __name__ == '__main__':
    rows = collect()
    last = None
    for rel, name, kind, label in rows:
        if rel != last:
            print(f'## {rel}')
            last = rel
        print(f'  {name} [{kind}] {label}')
    print(len(rows), 'campos en', len({r[0] for r in rows}), 'plantillas')
