"""Toma las capturas del manual en la aplicación real (con datos de ejemplo) y les pone marcas numeradas.

Uso: python tools/manual/capture.py URL_BASE CARPETA_SALIDA
Requiere Microsoft Edge y el paquete playwright (sin descargar navegadores).
"""
import os
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from procesos import PROCESOS  # noqa: E402

BASE, OUT = sys.argv[1].rstrip('/'), sys.argv[2]
PASSWORD = 'Ejemplo123!'
os.makedirs(OUT, exist_ok=True)

MARK_JS = r'''
(marks) => {
  document.querySelectorAll('.manual-mark').forEach(e => e.remove());
  const boxes = [];
  for (const [n, color] of marks) {
    const el = document.querySelector('[data-manual-mark="' + n + '"]');
    if (!el) continue;
    const r = el.getBoundingClientRect(), x = r.left + scrollX, y = r.top + scrollY;
    const box = document.createElement('div');
    box.className = 'manual-mark';
    Object.assign(box.style, {position: 'absolute', left: (x - 4) + 'px', top: (y - 4) + 'px', width: (r.width + 8) + 'px',
      height: (r.height + 8) + 'px', border: '3px solid #e4002b', borderRadius: '8px', zIndex: 99998, pointerEvents: 'none',
      boxShadow: '0 0 0 2px rgba(255,255,255,.85)'});
    const tag = document.createElement('div');
    tag.className = 'manual-mark';
    tag.textContent = n;
    Object.assign(tag.style, {position: 'absolute', left: Math.max(2, x - 18) + 'px', top: Math.max(2, y - 18) + 'px', width: '28px',
      height: '28px', borderRadius: '50%', background: '#e4002b', color: '#fff', font: '700 15px/28px Segoe UI, sans-serif',
      textAlign: 'center', zIndex: 99999, boxShadow: '0 1px 4px rgba(0,0,0,.4)', pointerEvents: 'none'});
    document.body.append(box, tag);
    boxes.push([x - 24, y - 24, x + r.width + 12, y + r.height + 12]);
  }
  return boxes;
}
'''


def locate(page, selector):
    if selector.startswith('texto='):
        rest = selector[6:]
        nth = 0
        if ' >> nth=' in rest:
            rest, nth = rest.split(' >> nth=')
        return page.locator('.sami-main, body').last.get_by_text(rest, exact=False).nth(int(nth))
    if ' >> nth=' in selector:
        sel, nth = selector.split(' >> nth=')
        return page.locator(sel).nth(int(nth))
    return page.locator(selector).first


def login(page, user):
    page.goto(BASE + '/auth/logout')
    if not user:
        page.goto(BASE + '/auth/login')
        return
    page.goto(BASE + '/auth/login')
    page.fill('#username', user)
    page.fill('#password', PASSWORD)
    page.click('#loginBtn')
    page.wait_for_load_state('networkidle')


def take(page, spec):
    page.goto(BASE + spec['url'])
    page.wait_for_load_state('networkidle')
    page.evaluate("document.querySelectorAll('.alert-dismissible').forEach(a => a.remove())")
    for step in spec['prepare']:
        if step[0] == 'click':
            locate(page, step[1]).click()
        elif step[0] == 'fill':
            locate(page, step[1]).fill(step[2])
            locate(page, step[1]).blur()
        elif step[0] == 'wait':
            page.wait_for_timeout(step[1])
    missing = []
    for selector, n in spec['marks']:
        loc = locate(page, selector)
        try:
            loc.evaluate('(el, n) => el.setAttribute("data-manual-mark", n)', str(n), timeout=2500)
        except Exception:
            missing.append((n, selector))
    page.evaluate('window.scrollTo(0, 0)')
    page.wait_for_timeout(250)
    boxes = page.evaluate(MARK_JS, [[str(n), ''] for _, n in spec['marks']])
    path = os.path.join(OUT, spec['key'] + '.png')
    width = page.viewport_size['width']
    if spec['full'] and boxes:
        height = page.evaluate('document.documentElement.scrollHeight')
        top = max(0, min(b[1] for b in boxes) - 140)
        bottom = min(height, max(b[3] for b in boxes) + 60)
        page.screenshot(path=path, full_page=True, clip={'x': 0, 'y': top, 'width': width, 'height': max(420, bottom - top)})
    else:
        page.screenshot(path=path)
    return missing


def main():
    only = set(sys.argv[3:])
    problems = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel='msedge')
        page = browser.new_page(viewport={'width': 1366, 'height': 860}, device_scale_factor=1.5, color_scheme='light',
                                locale='es-MX')
        current = 'x'
        for proc in PROCESOS:
            for spec in proc['capturas']:
                if only and spec['key'] not in only:
                    continue
                if spec['user'] != current:
                    login(page, spec['user'])
                    current = spec['user']
                missing = take(page, spec)
                print(spec['key'], 'OK' if not missing else f'FALTAN MARCAS {missing}', flush=True)
                problems += [(spec['key'], m) for m in missing]
        browser.close()
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
