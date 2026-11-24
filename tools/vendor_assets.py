"""Descarga a app/static/vendor las bibliotecas que usa la interfaz (para funcionar sin internet) y
cambia las plantillas para usarlas. Versiones fijas; se comprueba la huella publicada cuando existe."""
import base64
import hashlib
import os
import re
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENDOR = os.path.join(ROOT, 'app', 'static', 'vendor')
FA = 'https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/'
ASSETS = {
    'bootstrap/bootstrap.min.css': ('https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css', 'sha384-9ndCyUaIbzAi2FUVXJi0CjmCapSmO7SnpJef0486qhLnuZ2cdeRhO02iuK6FUUVM'),
    'bootstrap/bootstrap.bundle.min.js': ('https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js', 'sha384-geWF76RCwLtnZ8qwWowPQNguL3RmwHVBC9FhGdlKrxdiJJigb/j/68SIy3Te4Bkz'),
    'jquery/jquery-3.6.0.min.js': ('https://code.jquery.com/jquery-3.6.0.min.js', 'sha256-/xUj+3OJU5yExlq6GSYGSHk7tPXikynS7ogEvDej/m4='),
    'select2/select2.min.css': ('https://cdn.jsdelivr.net/npm/select2@4.1.0-rc.0/dist/css/select2.min.css', None),
    'select2/select2.min.js': ('https://cdn.jsdelivr.net/npm/select2@4.1.0-rc.0/dist/js/select2.min.js', None),
    'chartjs/chart.umd.js': ('https://cdn.jsdelivr.net/npm/chart.js@4.4.3/dist/chart.umd.js', None),
    'datatables/jquery.dataTables.min.js': ('https://cdn.datatables.net/1.13.7/js/jquery.dataTables.min.js', None),
    'datatables/dataTables.bootstrap5.min.js': ('https://cdn.datatables.net/1.13.7/js/dataTables.bootstrap5.min.js', None),
    'datatables/dataTables.bootstrap5.min.css': ('https://cdn.datatables.net/1.13.7/css/dataTables.bootstrap5.min.css', None),
    'sheetjs/xlsx.full.min.js': ('https://cdn.sheetjs.com/xlsx-0.20.2/package/dist/xlsx.full.min.js', None),
    'fontawesome/css/all.min.css': (FA + 'css/all.min.css', None),
    'fontawesome/webfonts/fa-solid-900.woff2': (FA + 'webfonts/fa-solid-900.woff2', None),
    'fontawesome/webfonts/fa-regular-400.woff2': (FA + 'webfonts/fa-regular-400.woff2', None),
    'fontawesome/webfonts/fa-brands-400.woff2': (FA + 'webfonts/fa-brands-400.woff2', None),
    'fontawesome/webfonts/fa-v4compatibility.woff2': (FA + 'webfonts/fa-v4compatibility.woff2', None),
}


def main():
    lines = []
    for rel, (url, sri) in ASSETS.items():
        path = os.path.join(VENDOR, *rel.split('/'))
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            data = urllib.request.urlopen(req, timeout=60).read()
            if sri:
                algo, expected = sri.split('-', 1)
                got = base64.b64encode(hashlib.new(algo, data).digest()).decode()
                if got != expected:
                    raise SystemExit(f'Huella distinta en {url}')
            open(path, 'wb').write(data)
        lines.append(f'{hashlib.sha256(open(path, "rb").read()).hexdigest()}  {rel}  {url}')
    open(os.path.join(VENDOR, 'FUENTES.txt'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    local = {url: rel for rel, (url, _) in ASSETS.items()}
    local['https://cdn.jsdelivr.net/npm/chart.js'] = 'chartjs/chart.umd.js'
    for folder in ('app/templates', 'app/roadmap/templates'):
        for base, _, files in os.walk(os.path.join(ROOT, folder)):
            for f in files:
                if f.endswith('.html'):
                    p = os.path.join(base, f)
                    s = open(p, encoding='utf-8').read()
                    n = s
                    for url in sorted(local, key=len, reverse=True):
                        n = re.sub('(src|href)="' + re.escape(url) + '"', lambda m: f'{m.group(1)}="{{{{ url_for(\'static\', filename=\'vendor/{local[url]}\') }}}}"', n)
                    n = re.sub(r'(<(?:script|link)[^>]*vendor/[^>]*?)\s+(?:integrity|crossorigin)="[^"]*"', r'\1', n)
                    if n != s:
                        open(p, 'w', encoding='utf-8').write(n)
                        print('actualizada', os.path.relpath(p, ROOT))
    print(len(ASSETS), 'archivos')


if __name__ == '__main__':
    main()
