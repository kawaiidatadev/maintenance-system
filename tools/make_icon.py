"""Genera el icono de SAMI (logo.ico, favicon.ico y PNG). Uso: python tools/make_icon.py"""
import math
import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def draw(size, detail=True):
    k = 8
    n = size * k
    img = Image.new('RGBA', (n, n), (0, 0, 0, 0))
    grad = Image.new('RGBA', (n, n))
    gd = ImageDraw.Draw(grad)
    top, bottom = (36, 92, 148), (13, 36, 60)
    for y in range(n):
        t = y / n
        gd.line([(0, y), (n, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)) + (255,))
    mask = Image.new('L', (n, n), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, n - 1, n - 1], radius=int(n * .22), fill=255)
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)
    c = n / 2
    if detail:
        # Engrane: anillo con ocho dientes
        ro, ri, rt = n * .335, n * .262, n * .405
        pts = []
        for i in range(8):
            base = i * math.pi / 4
            for off, r in ((-.235, ro), (-.17, rt), (.17, rt), (.235, ro)):
                pts.append((c + r * math.cos(base + off), c + r * math.sin(base + off)))
        d.polygon(pts, fill=(255, 255, 255, 255))
        d.ellipse([c - ro, c - ro, c + ro, c + ro], fill=(255, 255, 255, 255))
        d.ellipse([c - ri, c - ri, c + ri, c + ri], fill=(20, 54, 89, 255))
        w, gap, base_y, x0, heights = n * .085, n * .035, c + n * .135, c - n * .1625, (.12, .19, .27)
    else:
        w, gap, base_y, x0, heights = n * .17, n * .07, c + n * .27, c - n * .325, (.24, .38, .54)
    colors = ((255, 255, 255, 235), (255, 255, 255, 235), (255, 176, 59, 255))
    for i, (h, color) in enumerate(zip(heights, colors)):
        x = x0 + i * (w + gap)
        d.rounded_rectangle([x, base_y - n * h, x + w, base_y], radius=w * .22, fill=color)
    return img.resize((size, size), Image.LANCZOS)


def main():
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    frames = [draw(s, detail=s >= 32) for s in sizes]
    for path in ('logo.ico', os.path.join('app', 'static', 'favicon.ico')):
        frames[-1].save(os.path.join(ROOT, path), format='ICO', sizes=[(s, s) for s in sizes], append_images=frames[:-1])
    folder = os.path.join(ROOT, 'app', 'static', 'img')
    os.makedirs(folder, exist_ok=True)
    for s in (192, 512):
        draw(s).save(os.path.join(folder, f'sami-icon-{s}.png'))


if __name__ == '__main__':
    main()
