"""Motor de animación 2D automática del panel «Estudio de video».

Dibuja cada escena cuadro a cuadro con código (Pillow + numpy), en un solo
proceso y sin multiprocessing, para caber en instancias pequeñas
(512 MB de RAM, p. ej. Render Free). La mascota chibi, los fondos, los
objetos y los subtítulos palabra por palabra siguen el estilo ya aprobado
de «¿Te ha pasado?».

Una escena es un dict con: narracion, fondo, expresion, pose, objeto y
palabra_clave (opcional). Los valores válidos están en CATALOGO; cualquier
valor fuera de catálogo se corrige a uno por defecto en vez de fallar.
"""
import math
import random
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 720, 1280, 24

from common import CATALOGO_2D as CATALOGO, DEFECTO_2D as DEFECTO


def normalizar(scene):
    """Devuelve la escena con valores de catálogo (corrige los demás)."""
    s = dict(scene or {})
    for key, validos in CATALOGO.items():
        valor = str(s.get(key) or "").strip().lower()
        s[key] = valor if valor in validos else DEFECTO[key]
    s["narracion"] = str(s.get("narracion") or "").strip()
    s["palabra_clave"] = str(s.get("palabra_clave") or "").strip()[:28]
    return s


# ---------------------------------------------------------------- fuentes
_FONT_PATHS = [
    Path(__file__).resolve().parent / "fonts" / "NotoSans-Bold.ttf",
    Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]
_font_cache = {}


def _font_embebida():
    """Decodifica la fuente incluida en font_data.py a /tmp (una vez)."""
    destino = Path("/tmp/NotoSans-Bold.ttf")
    if not destino.exists():
        import base64
        from font_data import FONT_B64
        destino.write_bytes(base64.b64decode(FONT_B64))
    return destino


def font(size):
    size = max(10, int(round(size / 2.0)) * 2)  # cuantiza: menos fuentes
    if size not in _font_cache:
        if len(_font_cache) > 40:
            _font_cache.clear()
        f = None
        for p in _FONT_PATHS:
            if p.exists():
                try:
                    f = ImageFont.truetype(str(p), size)
                    break
                except Exception:
                    f = None
        if f is None:
            try:
                f = ImageFont.truetype(str(_font_embebida()), size)
            except Exception:
                f = None
        _font_cache[size] = f or ImageFont.load_default()
    return _font_cache[size]


# ---------------------------------------------------------------- utilidades
def lerp(a, b, k):
    return a + (b - a) * k


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def seg(t, a, b):
    return clamp((t - a) / (b - a)) if b > a else 1.0


def ease(k):
    return 1 - (1 - k) ** 3


def elastic(k):
    if k <= 0:
        return 0.0
    if k >= 1:
        return 1.0
    return 1 + 2.2 * (k - 1) ** 3 + 1.2 * (k - 1) ** 2  # rebote suave


def mix(c1, c2, k):
    return tuple(int(lerp(c1[i], c2[i], k)) for i in range(3))


def shade(c, k):  # k>0 aclara, k<0 oscurece
    if k >= 0:
        return mix(c, (255, 255, 255), k)
    return mix(c, (20, 8, 40), -k)


def rr(d, box, r, **kw):
    box = [int(round(v)) for v in box]
    r = max(0, min(int(r), (box[2] - box[0]) // 2 - 1,
                   (box[3] - box[1]) // 2 - 1))
    d.rounded_rectangle(box, radius=r, **kw)


def line(d, pts, fill, w=10):
    d.line(pts, fill=fill, width=max(1, int(w)), joint="curve")


def circle(d, cx, cy, r, **kw):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], **kw)


# ------------------------------------------------- volumen suave (plastilina)
# Cachés con límite: los tamaños se cuantizan para que los pulsos de escala
# reutilicen imágenes en vez de recalcularlas cada cuadro.
_blob_cache = {}
_capsule_cache = {}
_soft_cache = {}


def _q(v, paso=4):
    return max(paso, int(round(v / paso)) * paso)


def blob(w, h, color, light=0.38, dark=0.30, hi=(0.36, 0.30), alpha=255):
    """Elipse tipo plastilina: luz arriba-izquierda, sombra abajo, brillo."""
    paso = 8 if max(w, h) > 160 else 4
    w, h = _q(w, paso), _q(h, paso)
    alpha = min(255, int(round(alpha / 16.0)) * 16)
    key = (w, h, color, round(light, 2), round(dark, 2), hi, alpha)
    hit = _blob_cache.get(key)
    if hit is not None:
        return hit
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx / w - 0.5) * 2
    ny = (yy / h - 0.5) * 2
    r2 = nx ** 2 + ny ** 2
    lum = np.clip(0.5 - 0.34 * nx - 0.42 * ny - 0.30 * r2, -1, 1)
    base = np.array(color, np.float32)
    white = np.array([255, 255, 255], np.float32)
    deep = np.array([24, 10, 48], np.float32)
    pos = np.clip(lum, 0, 1)[..., None]
    neg = np.clip(-lum, 0, 1)[..., None]
    img = (base[None, None, :] * (1 - pos * light - neg * dark)
           + white[None, None, :] * (pos * light)
           + deep[None, None, :] * (neg * dark))
    hx, hy = hi[0] * w, hi[1] * h
    g = np.exp(-(((xx - hx) / (w * 0.20)) ** 2
                 + ((yy - hy) / (h * 0.16)) ** 2))
    img += (255 - img) * (g[..., None] * 0.35)
    alpha_arr = np.clip((1 - r2) * min(w, h) * 0.55, 0, 1) * alpha
    out = Image.fromarray(
        np.dstack([np.clip(img, 0, 255), alpha_arr]).astype(np.uint8), "RGBA")
    if len(_blob_cache) > 500:
        _blob_cache.clear()
    _blob_cache[key] = out
    return out


def paste_blob(im, cx, cy, w, h, color, **kw):
    b = blob(w, h, color, **kw)
    im.alpha_composite(b, (int(cx - b.width / 2), int(cy - b.height / 2)))


def soft_ellipse(im, box, color_rgba, blur=14):
    """Elipse difusa (sombras y brillos), cacheada por tamaño y color."""
    w = _q(box[2] - box[0], 16)
    h = _q(box[3] - box[1], 16)
    key = (w, h, color_rgba, int(blur))
    lay = _soft_cache.get(key)
    if lay is None:
        pad = int(blur * 2.2) + 2
        lay = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
        ImageDraw.Draw(lay).ellipse([pad, pad, pad + w, pad + h],
                                    fill=color_rgba)
        lay = lay.filter(ImageFilter.GaussianBlur(blur))
        if len(_soft_cache) > 160:
            _soft_cache.clear()
        _soft_cache[key] = lay
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    im.alpha_composite(lay, (int(cx - lay.width / 2),
                             int(cy - lay.height / 2)))


def capsule(im, p0, p1, width, color, hi=True):
    """Extremidad cápsula con volumen: sombra, base, luz superior."""
    dx = int(round((p1[0] - p0[0]) / 8.0)) * 8
    dy = int(round((p1[1] - p0[1]) / 8.0)) * 8
    width = _q(width)
    key = (dx, dy, width, color, hi)
    lay = _capsule_cache.get(key)
    pad = int(width * 0.75) + 8
    if lay is None:
        x0, y0 = min(0, dx) - pad, min(0, dy) - pad
        x1, y1 = max(0, dx) + pad, max(0, dy) + pad
        lay = Image.new("RGBA", (max(2, x1 - x0), max(2, y1 - y0)),
                        (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        a = (-x0, -y0)
        b = (dx - x0, dy - y0)
        ln = max(1.0, math.hypot(dx, dy))
        px, py = -dy / ln, dx / ln
        if py > 0:
            px, py = -px, -py
        dark = shade(color, -0.28) + (255,)
        d.line([a, b], fill=dark, width=int(width))
        for q in (a, b):
            d.ellipse([q[0] - width / 2, q[1] - width / 2,
                       q[0] + width / 2, q[1] + width / 2], fill=dark)
        off = width * 0.13
        q0 = (a[0] + px * off, a[1] + py * off)
        q1 = (b[0] + px * off, b[1] + py * off)
        d.line([q0, q1], fill=color + (255,), width=int(width * 0.82))
        for q in (q0, q1):
            d.ellipse([q[0] - width * .41, q[1] - width * .41,
                       q[0] + width * .41, q[1] + width * .41],
                      fill=color + (255,))
        if hi:
            off2 = width * 0.30
            r0 = (a[0] + px * off2, a[1] + py * off2)
            r1 = (b[0] + px * off2, b[1] + py * off2)
            d.line([r0, r1], fill=shade(color, 0.42) + (150,),
                   width=max(3, int(width * 0.20)))
        lay = lay.filter(ImageFilter.GaussianBlur(2.2))
        if len(_capsule_cache) > 300:
            _capsule_cache.clear()
        _capsule_cache[key] = lay
    im.alpha_composite(lay, (int(p0[0] + min(0, dx) - pad),
                             int(p0[1] + min(0, dy) - pad)))


# ------------------------------------------------------------------- paleta
SKIN = (255, 205, 165)
SKIN_D = (242, 176, 132)
BLUSH = (255, 138, 150)
HAIR = (58, 40, 34)
BROW = (74, 50, 40)
HOOD = (24, 196, 178)       # hoodie verde azulado de la mascota
HOOD_D = (14, 158, 146)
PANTS = (72, 92, 196)
PANTS_D = (54, 70, 164)
SHOE = (255, 206, 74)
INK = (43, 30, 74)

# ------------------------------------------------------------------- fondos
_TEMAS = {
    "morado": ((96, 52, 180), (128, 62, 196), (52, 34, 128),
               [(90, 260, 260, 300, (190, 90, 230), 120),
                (650, 700, 300, 340, (40, 190, 220), 90),
                (360, 1180, 420, 220, (255, 120, 190), 70)]),
    "azul": ((16, 110, 190), (24, 150, 220), (18, 60, 140),
             [(640, 240, 280, 300, (255, 214, 90), 100),
              (60, 760, 300, 340, (120, 90, 230), 100),
              (380, 1200, 440, 220, (30, 220, 190), 80)]),
    "verde": ((18, 150, 110), (34, 186, 130), (14, 96, 96),
              [(650, 260, 290, 300, (255, 230, 130), 110),
               (50, 800, 300, 330, (40, 190, 220), 90),
               (380, 1210, 440, 220, (150, 240, 170), 80)]),
    "naranja": ((240, 150, 60), (246, 178, 74), (196, 84, 120),
                [(650, 260, 300, 320, (255, 240, 160), 130),
                 (50, 820, 300, 340, (150, 90, 220), 90),
                 (380, 1210, 440, 220, (255, 170, 90), 90)]),
    "rosa": ((196, 70, 150), (226, 96, 160), (110, 44, 140),
             [(80, 300, 280, 320, (255, 190, 90), 110),
              (660, 820, 300, 330, (90, 200, 240), 90),
              (360, 1200, 440, 220, (255, 130, 170), 80)]),
    "noche": ((24, 28, 84), (38, 40, 118), (12, 14, 52),
              [(620, 220, 260, 280, (90, 110, 240), 110),
               (70, 780, 300, 330, (150, 90, 230), 90),
               (380, 1210, 440, 220, (70, 160, 220), 70)]),
}
_bg_cache = {}

_rng = random.Random(11)
PARTICLES = [(_rng.random() * W, _rng.random() * H, _rng.uniform(3, 9),
              _rng.uniform(8, 26), _rng.random() * 6.28,
              _rng.choice([(255, 230, 140), (170, 245, 255),
                           (255, 190, 220), (255, 255, 255)]))
             for _ in range(46)]
STARS = [(_rng.random() * W, _rng.random() * 900, _rng.uniform(7, 15),
          _rng.random() * 6.28) for _ in range(14)]


def _make_bg(tema):
    top, mid, bot, blobs = _TEMAS[tema]
    k = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    top = np.array(top, np.float32)
    mid = np.array(mid, np.float32)
    bot = np.array(bot, np.float32)
    arriba = top[None, :] * (1 - k * 2) + mid[None, :] * (k * 2)
    abajo = mid[None, :] * (1 - (k - .5) * 2) + bot[None, :] * ((k - .5) * 2)
    filas = np.where(k < .5, arriba, abajo)
    img = np.repeat(filas[:, None, :], W, axis=1)
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for (x, y, rx, ry, col, a) in blobs:
        d.ellipse([x - rx, y - ry, x + rx, y + ry], fill=col + (a,))
    im.alpha_composite(lay.filter(ImageFilter.GaussianBlur(70)))
    # suelo suave horneado en el fondo (no se recalcula por cuadro)
    soft_ellipse(im, [-180, 1010, 900, 1240], (30, 16, 80, 110), 40)
    soft_ellipse(im, [-60, 1035, 780, 1185], (255, 255, 255, 46), 34)
    return im


def background(t, tema):
    base = _bg_cache.get(tema)
    if base is None:
        if len(_bg_cache) >= len(_TEMAS):
            _bg_cache.clear()
        base = _bg_cache[tema] = _make_bg(tema)
    im = base.copy()
    d = ImageDraw.Draw(im, "RGBA")
    for x, y, r, sp, ph, col in PARTICLES:
        yy = (y - t * sp) % H
        xx = x + math.sin(t * .8 + ph) * 12
        a = int(90 + 70 * math.sin(t * 2 + ph))
        d.ellipse([xx - r, yy - r, xx + r, yy + r],
                  fill=col + (max(30, a),))
    for x, y, r, ph in STARS:  # destellos de 4 puntas
        yy = y + math.sin(t * 1.4 + ph) * 16
        s = r * (0.75 + 0.25 * math.sin(t * 3 + ph))
        d.polygon([(x, yy - s), (x + s * .22, yy - s * .22), (x + s, yy),
                   (x + s * .22, yy + s * .22), (x, yy + s),
                   (x - s * .22, yy + s * .22), (x - s, yy),
                   (x - s * .22, yy - s * .22)], fill=(255, 240, 170, 190))
    return im


def contact_shadow(im, cx, cy, w=380):
    soft_ellipse(im, [cx - w / 2, cy - 26, cx + w / 2, cy + 30],
                 (26, 10, 64, 130), 20)


# ---------------------------------------------------------------- personaje
def hand_blob(im, x, y, s=1.0, ang=90):
    paste_blob(im, x, y, 52 * s, 58 * s, SKIN, light=.34, dark=.26)
    d = ImageDraw.Draw(im, "RGBA")
    base = math.radians(ang)
    for spread in (-26, 0, 26):
        a = base + math.radians(spread)
        x0, y0 = x + math.cos(a) * 16 * s, y + math.sin(a) * 16 * s
        x1, y1 = x + math.cos(a) * 30 * s, y + math.sin(a) * 30 * s
        line(d, [(x0, y0), (x1, y1)], shade(SKIN, -0.18) + (170,), 4 * s)
    paste_blob(im, x - 10 * s, y - 14 * s, 20 * s, 14 * s,
               shade(SKIN, .30), light=.5, dark=.1)


def shoe_blob(im, x, y, flip=1, color=SHOE, s=1.0):
    soft_ellipse(im, [x - 62 * s, y - 8 * s, x + 62 * s, y + 20 * s],
                 (26, 10, 64, 110), 10)
    paste_blob(im, x, y - 10 * s, 124 * s, 44 * s, (255, 252, 248),
               light=.30, dark=.22)
    paste_blob(im, x + flip * 6 * s, y - 36 * s, 114 * s, 72 * s, color,
               light=.42, dark=.30)
    paste_blob(im, x + flip * 36 * s, y - 40 * s, 54 * s, 48 * s,
               shade(color, .34), light=.5, dark=.12)
    d = ImageDraw.Draw(im, "RGBA")
    line(d, [(x - 30 * s, y - 46 * s), (x + 6 * s, y - 38 * s)],
         shade(color, -.30) + (150,), 6 * s)
    line(d, [(x - 22 * s, y - 34 * s), (x + 14 * s, y - 27 * s)],
         shade(color, -.30) + (120,), 5 * s)


_hair = None


def _hair_image():
    """Masa de pelo de la mascota, dibujada una sola vez y reutilizada."""
    global _hair
    if _hair is not None:
        return _hair
    hair = Image.new("RGBA", (380, 360), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hair)
    cx, cy = 190, 230  # centro de la cara dentro de la capa
    hd.pieslice([cx - 160, cy - 168, cx + 160, cy + 92], 176, 364,
                fill=HAIR + (255,))
    for dx, dy, rw, rh in [(-108, -84, 74, 54), (-40, -104, 86, 58),
                           (36, -100, 84, 56), (106, -78, 64, 50),
                           (-72, -72, 58, 40), (72, -70, 56, 40)]:
        hd.ellipse([cx + dx - rw, cy + dy - rh, cx + dx + rw, cy + dy + rh],
                   fill=HAIR + (255,))
    hd.ellipse([cx - 46, cy - 196, cx + 58, cy - 118], fill=HAIR + (255,))
    for s in (-1, 1):
        hd.rounded_rectangle([cx + s * 138 - 24, cy - 96,
                              cx + s * 138 + 24, cy + 6], radius=22,
                             fill=HAIR + (255,))
    _hair = hair.filter(ImageFilter.GaussianBlur(2.4))
    return _hair


def sneeze_cloud(im, cx, cy, t):
    """Nube de estornudo que sale de la nariz en ciclos cortos."""
    k = (t % 1.3) / 1.3
    if k > 0.55:
        return
    p = k / 0.55
    alpha = int(235 * (1 - p * 0.75))
    for i, (dx, dy, r) in enumerate([(46, 26, 34), (96, 12, 46),
                                     (150, 30, 38), (196, 6, 28),
                                     (120, 58, 30)]):
        x = cx + dx * (0.35 + 0.85 * p)
        y = cy + dy + math.sin(t * 9 + i * 2) * 5 - p * 16
        rr_ = r * (0.45 + 0.85 * p)
        lay = blob(rr_ * 2, rr_ * 1.7, (245, 250, 255), light=.5, dark=.08,
                   alpha=alpha)
        im.alpha_composite(lay, (int(x - lay.width / 2),
                                 int(y - lay.height / 2)))
    d = ImageDraw.Draw(im, "RGBA")  # gotitas
    for i in range(7):
        a = -0.5 + i * 0.22
        dist = (60 + i * 26) * (0.3 + p)
        x = cx + 30 + math.cos(a) * dist
        y = cy + 34 + math.sin(a) * dist * 0.7
        circle(d, x, y, 5.5 * (1 - p * .5), fill=(170, 225, 255, alpha))


def head_chibi(im, cx, cy, expr="calm", t=0, look=0):
    """Cabeza enorme de la mascota. cy = centro de la cara."""
    for s in (-1, 1):
        paste_blob(im, cx + s * 146, cy + 18, 56, 72, SKIN_D,
                   light=.30, dark=.30)
    paste_blob(im, cx, cy, 302, 276, SKIN, light=.36, dark=.24,
               hi=(0.38, 0.30))
    soft_ellipse(im, [cx - 92, cy + 104, cx + 92, cy + 152],
                 (196, 118, 84, 90), 16)
    im.alpha_composite(_hair_image(), (int(cx - 190), int(cy - 230)))
    soft_ellipse(im, [cx - 118, cy - 176, cx + 52, cy - 104],
                 (214, 164, 128, 120), 20)
    soft_ellipse(im, [cx + 58, cy - 168, cx + 148, cy - 108],
                 (255, 220, 190, 70), 18)
    d = ImageDraw.Draw(im, "RGBA")
    for s in (-1, 1):
        soft_ellipse(im, [cx + s * 96 - 42, cy + 38, cx + s * 96 + 42,
                          cy + 84], BLUSH + (105,), 15)
    blink = expr in ("calm", "wow", "worry") and ((t * .9 + .3) % 3.4) < .11
    brow_bounce = math.sin(t * 5.0) * 2.5
    for s in (-1, 1):
        ex = cx + s * 62 + look
        ey = cy + 12
        if expr == "dizzy":
            line(d, [(ex - 20, ey - 18), (ex + 20, ey + 20)],
                 (70, 44, 40, 255), 11)
            line(d, [(ex + 20, ey - 18), (ex - 20, ey + 20)],
                 (70, 44, 40, 255), 11)
            circle(d, ex - 20, ey - 18, 5.5, fill=(70, 44, 40, 255))
            circle(d, ex + 20, ey + 20, 5.5, fill=(70, 44, 40, 255))
        elif expr == "estornudo":  # ojos apretados > <
            line(d, [(ex - s * 26, ey - 16), (ex + s * 18, ey + 4)],
                 (70, 44, 40, 255), 12)
            line(d, [(ex + s * 18, ey + 4), (ex - s * 26, ey + 24)],
                 (70, 44, 40, 255), 12)
            circle(d, ex + s * 18, ey + 4, 6, fill=(70, 44, 40, 255))
        elif expr == "relief" or blink:
            d.arc([ex - 26, ey - 18, ex + 26, ey + 26], 14, 166,
                  fill=(70, 44, 40, 255), width=11)
        else:
            eh = 84 if expr == "wow" else 76
            paste_blob(im, ex, ey, 60, eh, (255, 255, 255),
                       light=.22, dark=.20, hi=(0.36, 0.26))
            d = ImageDraw.Draw(im, "RGBA")
            ix = ex + look * .45
            iy = ey + (6 if expr == "wow" else 4)
            paste_blob(im, ix, iy, 42, 50, (96, 58, 36),
                       light=.30, dark=.34, hi=(0.36, 0.28))
            paste_blob(im, ix, iy + 2, 26, 32, (26, 18, 22),
                       light=.18, dark=.20)
            circle(d, ix - 8, iy - 12, 7.5, fill=(255, 255, 255, 255))
            circle(d, ix + 8, iy + 9, 4.0, fill=(255, 255, 255, 235))
            d.arc([ex - 31, ey - eh / 2 - 4, ex + 31, ey + eh * .18],
                  192, 348, fill=(88, 56, 44, 255), width=9)
        by = cy - 48 + brow_bounce - (16 if expr == "wow"
                                      else 6 if expr == "relief" else 0)
        if expr == "estornudo":
            by -= 8
        tilt = (13 if expr in ("worry", "dizzy", "estornudo")
                else -5 if expr == "wow" else 3) * s
        line(d, [(ex - 27, by - tilt), (ex + 27, by + tilt)],
             BROW + (255,), 15)
        circle(d, ex - 27, by - tilt, 7.5, fill=BROW + (255,))
        circle(d, ex + 27, by + tilt, 7.5, fill=BROW + (255,))
    paste_blob(im, cx, cy + 40, 26, 20, shade(SKIN, -.10),
               light=.42, dark=.18)
    my = cy + 76
    if expr in ("wow", "estornudo"):
        big = 1.25 if expr == "estornudo" else 1.0
        paste_blob(im, cx, my + 8, 52 * big, 62 * big, (146, 58, 58),
                   light=.20, dark=.34)
        paste_blob(im, cx, my + 24 * big, 34 * big, 26 * big,
                   (248, 130, 140), light=.36, dark=.16)
        rr(d, [cx - 21 * big, my - 16, cx + 21 * big, my - 2], 7,
           fill=(255, 255, 255, 255))
    elif expr in ("worry", "dizzy"):
        pts = [(cx - 34 + i * 11.3, my + 8 + (8 if i % 2 else -3))
               for i in range(7)]
        line(d, pts, (168, 84, 66, 255), 9)
        for p in pts[::2]:
            circle(d, p[0], p[1], 4.5, fill=(168, 84, 66, 255))
    elif expr == "relief":
        paste_blob(im, cx, my + 4, 76, 52, (146, 58, 58),
                   light=.20, dark=.30)
        paste_blob(im, cx, my + 16, 46, 28, (248, 130, 140),
                   light=.36, dark=.16)
        rr(d, [cx - 32, my - 14, cx + 32, my + 2], 8,
           fill=(255, 255, 255, 255))
        soft_ellipse(im, [cx - 40, my - 30, cx + 40, my - 6],
                     SKIN + (255,), 5)
    else:
        d.arc([cx - 38, my - 30, cx + 38, my + 26], 16, 164,
              fill=(168, 84, 66, 255), width=11)
        circle(d, cx - 38, my - 4, 5.5, fill=(168, 84, 66, 255))
        circle(d, cx + 38, my - 4, 5.5, fill=(168, 84, 66, 255))
    if expr in ("worry", "dizzy"):
        gx, gy = cx + 168, cy - 44 + math.sin(t * 6) * 5
        d.polygon([(gx, gy - 30), (gx - 15, gy + 10), (gx + 15, gy + 10)],
                  fill=(120, 212, 255, 255))
        paste_blob(im, gx, gy + 12, 32, 34, (120, 212, 255),
                   light=.48, dark=.20)
        circle(d, gx - 6, gy + 5, 5, fill=(255, 255, 255, 255))


def torso(im, cx, top, bottom, hood=HOOD, hood_d=HOOD_D, emblem=True):
    paste_blob(im, cx, (top + bottom) / 2, 252, bottom - top + 30, hood,
               light=.36, dark=.30, hi=(0.34, 0.24))
    d = ImageDraw.Draw(im, "RGBA")
    d.arc([cx - 52, top - 16, cx + 52, top + 62], 12, 168,
          fill=shade(hood, -.30) + (255,), width=16)
    for s in (-1, 1):
        line(d, [(cx + s * 30, top + 34), (cx + s * 40, top + 88)],
             (255, 255, 255, 255), 10)
        paste_blob(im, cx + s * 41, top + 94, 20, 20, SHOE,
                   light=.45, dark=.22)
    ey = top + 104
    if emblem:  # medallón amarillo con rayo
        paste_blob(im, cx, ey, 78, 78, SHOE, light=.44, dark=.26)
        d = ImageDraw.Draw(im, "RGBA")
        d.polygon([(cx + 9, ey - 27), (cx - 17, ey + 6), (cx - 2, ey + 6),
                   (cx - 10, ey + 29), (cx + 19, ey - 7), (cx + 3, ey - 7)],
                  fill=(238, 128, 36, 255))
    else:
        paste_blob(im, cx, ey, 70, 70, (255, 138, 190), light=.44, dark=.26)
        d = ImageDraw.Draw(im, "RGBA")
        d.polygon([(cx, ey + 24), (cx - 26, ey - 4), (cx - 12, ey - 22),
                   (cx, ey - 10), (cx + 12, ey - 22), (cx + 26, ey - 4)],
                  fill=(226, 62, 110, 255))
    py = bottom - 58
    paste_blob(im, cx, py + 20, 142, 58, hood_d, light=.26, dark=.30)
    paste_blob(im, cx, bottom - 4, 216, 44, hood_d, light=.32, dark=.30)


def arm(im, shoulder, elbow, wrist, hood=HOOD, hood_d=HOOD_D, hand_ang=90):
    capsule(im, shoulder, elbow, 74, hood)
    capsule(im, elbow, wrist, 64, hood)
    cuff = (lerp(elbow[0], wrist[0], .74), lerp(elbow[1], wrist[1], .74))
    capsule(im, cuff, wrist, 66, hood_d, hi=False)
    hand_blob(im, wrist[0], wrist[1] + 16, 1.0, hand_ang)


def leg(im, pts, color):
    for i in range(len(pts) - 1):
        capsule(im, pts[i], pts[i + 1], 82 - i * 8, color)
    p0, p1 = pts[-2], pts[-1]
    c0 = (lerp(p0[0], p1[0], .72), lerp(p0[1], p1[1], .72))
    capsule(im, c0, p1, 72, shade(color, -.16), hi=False)


# Capa local del personaje: cadera (360, 592), suelo 860, alto 900.
_LW, _LH, _HIP_Y, _GROUND = 720, 900, 592, 860


def char(im, cx, ground, t, expr="calm", pose="stand", scale=1.0,
         hood=HOOD, hood_d=HOOD_D, pants=PANTS, pants_d=PANTS_D,
         emblem=True, cap=None, look=0):
    """Mascota de pie con pose; ground = línea del suelo en la escena."""
    lay = Image.new("RGBA", (_LW, _LH), (0, 0, 0, 0))
    hip_x = 360.0
    if expr == "estornudo":  # sacudida corta al estornudar
        k = (t % 1.3) / 1.3
        if k < 0.3:
            hip_x += math.sin(t * 42) * 5
    bob = -abs(math.sin(t * 2.6)) * 8
    if pose == "walk":
        ph = t * 7
        bob = -abs(math.sin(ph)) * 13
        foot_l = (360 - 82 + math.sin(ph) * 84,
                  _GROUND - max(0, math.cos(ph)) * 50)
        foot_r = (360 + 82 - math.sin(ph) * 84,
                  _GROUND - max(0, -math.cos(ph)) * 50)
    elif pose == "hop":
        bob = -abs(math.sin(t * 5.4)) * 34
        foot_l, foot_r = (268, _GROUND - 8), (452, _GROUND - 8)
    else:
        foot_l, foot_r = (262, _GROUND), (458, _GROUND)
    hip = (hip_x, _HIP_Y + bob)
    contact_shadow(lay, 360, _GROUND + 18, 430)
    knee_l = ((hip[0] + foot_l[0]) / 2 - 16, (hip[1] + foot_l[1]) / 2)
    knee_r = ((hip[0] + foot_r[0]) / 2 + 16, (hip[1] + foot_r[1]) / 2)
    leg(lay, [(hip[0] - 52, hip[1] + 16), knee_l,
              (foot_l[0], foot_l[1] - 34)], pants)
    leg(lay, [(hip[0] + 52, hip[1] + 16), knee_r,
              (foot_r[0], foot_r[1] - 34)], pants_d)
    shoe_blob(lay, foot_l[0] - 8, foot_l[1] + 6, -1)
    shoe_blob(lay, foot_r[0] + 8, foot_r[1] + 6, 1)
    tx, ty = hip
    paste_blob(lay, tx, ty + 30, 240, 110, pants_d, light=.32, dark=.30)
    swing = math.sin(t * 2.6) * 16
    arms = {  # (codo_l, muñeca_l, áng_l, codo_r, muñeca_r, áng_r) rel. cadera
        "stand": ((-182, -104 + swing), (-196, -40 + swing), 104,
                  (182, -104 - swing), (196, -40 - swing), 76),
        "walk": ((-182, -104 - swing * 2), (-196, -40 - swing * 2), 104,
                 (182, -104 + swing * 2), (196, -40 + swing * 2), 76),
        "point": ((-182, -104), (-196, -40), 104, (196, -238), (238, -348), 40),
        "shrug": ((-204, -168), (-252, -252), 130, (204, -168), (252, -252), 50),
        "hold": ((-168, -96), (-58, -18), 70, (168, -96), (58, -18), 110),
        "hug": ((-150, -150), (66, -196), 30, (150, -150), (-66, -196), 150),
        "stretch": ((-196, -262), (-238, -392), 120,
                    (196, -262), (238, -392), 60),
        "cover": ((-182, -104), (-196, -40), 104, (168, -212), (52, -282), 160),
        "think": ((-182, -104), (-196, -40), 104, (164, -160), (64, -262), 150),
        "wave": ((-182, -104), (-196, -40), 104,
                 (206, -252), (252, -368 + math.sin(t * 9) * 22), 30),
        "press": ((-182, -104), (-196, -40), 104, (210, -120), (292, -96), 20),
    }.get(pose)
    if arms is None:
        arms = ((-182, -104), (-196, -40), 104, (182, -104), (196, -40), 76)
    el, wl, al, er, wr, ar = arms

    def draw_arms():
        arm(lay, (tx - 104, ty - 188), (tx + el[0], ty + el[1]),
            (tx + wl[0], ty + wl[1]), hood, hood_d, al)
        arm(lay, (tx + 104, ty - 188), (tx + er[0], ty + er[1]),
            (tx + wr[0], ty + wr[1]), hood, hood_d, ar)

    if pose not in ("hug", "hold"):
        draw_arms()
    torso(lay, tx, ty - 244, ty + 58, hood, hood_d, emblem)
    if pose in ("hug", "hold"):
        draw_arms()
    head_cy = ty - 366
    head_chibi(lay, tx, head_cy, expr, t=t, look=look)
    if expr == "estornudo":
        sneeze_cloud(lay, tx + 40, head_cy + 30, t)
    if cap:
        paste_blob(lay, tx, head_cy - 138, 300, 128, cap,
                   light=.42, dark=.28)
        paste_blob(lay, tx + 128, head_cy - 104, 150, 44,
                   shade(cap, -.14), light=.42, dark=.26)
        paste_blob(lay, tx, head_cy - 196, 44, 34, shade(cap, .30),
                   light=.5, dark=.18)
    bbox = lay.getbbox()
    if not bbox:
        return
    lay = lay.crop(bbox)
    if scale != 1.0:
        lay = lay.resize((max(2, int(lay.width * scale)),
                          max(2, int(lay.height * scale))), Image.BOX)
    im.alpha_composite(lay, (int(cx + (bbox[0] - 360) * scale),
                             int(ground + (bbox[1] - _GROUND) * scale)))


# ------------------------------------------------------------------- objetos
def obj_sol(im, cx, cy, t, s=1.0):
    r = 104 * s * (1 + .04 * math.sin(t * 3))
    d = ImageDraw.Draw(im, "RGBA")
    for i in range(12):
        a = i * math.pi / 6 + t * .25
        line(d, [(cx + math.cos(a) * r * 1.18, cy + math.sin(a) * r * 1.18),
                 (cx + math.cos(a) * r * 1.52, cy + math.sin(a) * r * 1.52)],
             (255, 206, 74, 255), 16 * s)
    soft_ellipse(im, [cx - r * 1.5, cy - r * 1.5, cx + r * 1.5, cy + r * 1.5],
                 (255, 206, 74, 80), 30)
    paste_blob(im, cx, cy, r * 2, r * 2, (255, 206, 74), light=.5, dark=.2)
    paste_blob(im, cx - r * .34, cy - r * .38, r * .7, r * .44,
               (255, 244, 200), light=.55, dark=.08)
    d = ImageDraw.Draw(im, "RGBA")  # carita amable
    for sgn in (-1, 1):
        d.arc([cx + sgn * r * .42 - r * .16, cy - r * .28,
               cx + sgn * r * .42 + r * .16, cy + r * .08], 14, 166,
              fill=(160, 96, 30, 255), width=max(4, int(9 * s)))
        soft_ellipse(im, [cx + sgn * r * .58 - r * .2, cy + r * .08,
                          cx + sgn * r * .58 + r * .2, cy + r * .36],
                     (255, 150, 110, 110), 10)
    d.arc([cx - r * .34, cy - r * .06, cx + r * .34, cy + r * .52], 16, 164,
          fill=(160, 96, 30, 255), width=max(4, int(10 * s)))


def obj_puerta(im, cx, ground, t, open_k):
    top = ground - 760
    color = (255, 150, 90)
    soft_ellipse(im, [cx - 230, ground - 30, cx + 230, ground + 44],
                 (26, 10, 64, 120), 20)
    d = ImageDraw.Draw(im, "RGBA")
    rr(d, [cx - 196, top, cx + 196, ground], 60,
       fill=shade(color, -.34) + (255,))
    rr(d, [cx - 164, top + 32, cx + 164, ground], 46, fill=(64, 40, 130, 255))
    rr(d, [cx - 164, top + 32, cx + 164, ground], 46,
       fill=(255, 214, 130, int(60 + 150 * open_k)))
    if open_k > .2:
        obj_sol(im, cx + 62, top + 240, t, s=.62)
        d = ImageDraw.Draw(im, "RGBA")
    w = 328 * (1 - 0.82 * open_k)
    x0 = cx - 164
    rr(d, [x0, top + 32, x0 + w, ground], 40, fill=color + (255,))
    if w > 70:
        rr(d, [x0 + 26, top + 84, x0 + w - 26, top + 330], 30,
           fill=shade(color, .20) + (200,))
        rr(d, [x0 + 26, top + 384, x0 + w - 26, ground - 70], 30,
           fill=shade(color, .14) + (200,))
    if w > 90:
        paste_blob(im, x0 + w - 44, (top + ground) / 2 + 40, 42, 42, SHOE,
                   light=.5, dark=.22)
    if open_k > .15:
        for i in range(7):
            a = i * 0.9 + t * 2
            x = cx + 60 + math.cos(a) * 150
            y = top + 260 + math.sin(a) * 240
            paste_blob(im, x, y, 16, 16, (255, 240, 170), light=.55, dark=.1)


def obj_cerebro(im, cx, cy, t, s=1.0):
    pulse = 1 + .05 * math.sin(t * 4)
    s *= pulse
    col = (255, 146, 178)
    for dx, dy, r in [(-58, 8, 104), (0, -40, 124), (60, 6, 104),
                      (-30, 40, 92), (34, 40, 92)]:
        paste_blob(im, cx + dx * s, cy + dy * s, r * s, r * .88 * s, col,
                   light=.42, dark=.26)
    d = ImageDraw.Draw(im, "RGBA")
    for i, dx in enumerate((-58, 0, 58)):
        x = cx + dx * s
        y = cy + (-52 if i == 1 else -34) * s + math.sin(t * 3 + i * 2) * 5 * s
        d.arc([x - 24 * s, y - 14 * s, x + 24 * s, y + 22 * s], 205, 335,
              fill=shade(col, -.34) + (200,), width=max(3, int(7 * s)))
    for sgn in (-1, 1):
        circle(d, cx + sgn * 30 * s, cy + 6 * s, 6.5 * s,
               fill=(90, 44, 76, 255))
        circle(d, cx + sgn * 30 * s - 2 * s, cy + 3 * s, 2.2 * s,
               fill=(255, 255, 255, 255))
    d.arc([cx - 24 * s, cy + 8 * s, cx + 24 * s, cy + 42 * s], 16, 164,
          fill=(150, 64, 104, 255), width=max(3, int(6 * s)))
    for i in range(6):  # destellos alrededor
        a = i * 1.05 + t * 1.6
        x, y = cx + math.cos(a) * 132 * s, cy + math.sin(a) * 104 * s
        paste_blob(im, x, y, 18 * s, 18 * s, (255, 228, 110),
                   light=.5, dark=.18)
    # dos cables que bajan y se cruzan (ojo y nariz)
    for sgn, col_c in ((-1, (110, 255, 216)), (1, (255, 178, 96))):
        pts = []
        for i in range(25):
            k = i / 24
            x = cx + sgn * (66 - 132 * k) * s + math.sin(k * 5) * 16 * s
            y = cy + (86 + 190 * k) * s
            pts.append((x, y))
        line(d, pts, col_c + (255,), 13 * s)
        for j in range(4):  # señal viajando por el cable
            k = (t * .45 + j / 4) % 1.0
            idx = min(24, int(k * 24))
            paste_blob(im, pts[idx][0], pts[idx][1], 26 * s, 26 * s, col_c,
                       light=.55, dark=.1)


def obj_corazon(im, cx, cy, t, s=1.0):
    s *= 1 + .10 * (0.5 + 0.5 * math.sin(t * 5.5))
    color = (244, 84, 110)
    paste_blob(im, cx - 34 * s, cy - 26 * s, 84 * s, 84 * s, color,
               light=.48, dark=.24)
    paste_blob(im, cx + 34 * s, cy - 26 * s, 84 * s, 84 * s, color,
               light=.48, dark=.24)
    d = ImageDraw.Draw(im, "RGBA")
    d.polygon([(cx - 72 * s, cy - 6 * s), (cx + 72 * s, cy - 6 * s),
               (cx, cy + 88 * s)], fill=color + (255,))
    paste_blob(im, cx - 38 * s, cy - 48 * s, 34 * s, 24 * s,
               (255, 190, 205), light=.55, dark=.08)
    for sgn in (-1, 1):  # latido: arcos que se expanden
        for i in range(2):
            r = (96 + i * 34 + (t * 46) % 34) * s
            d.arc([cx - r, cy - r * .8, cx + r, cy + r * .8],
                  200 if sgn < 0 else -20, 340 if sgn < 0 else 160,
                  fill=(255, 170, 190, 150), width=max(3, int(7 * s)))


def obj_reloj(im, cx, cy, t, s=1.0):
    r = 104 * s
    paste_blob(im, cx, cy, r * 2.15, r * 2.15, (255, 252, 248),
               light=.36, dark=.24)
    d = ImageDraw.Draw(im, "RGBA")
    circle(d, cx, cy, r, outline=(72, 92, 196, 255), width=max(5, int(14 * s)))
    for i in range(12):
        a = i * math.pi / 6
        line(d, [(cx + math.sin(a) * r * .76, cy - math.cos(a) * r * .76),
                 (cx + math.sin(a) * r * .90, cy - math.cos(a) * r * .90)],
             INK + (255,), 8 * s)
    for ang, ln, col, wd in [(t * 2.2, r * .82, (240, 84, 96), 12),
                             (t * 2.2 / 12 + 2.2, r * .55, (72, 92, 196), 15)]:
        line(d, [(cx, cy), (cx + math.sin(ang) * ln, cy - math.cos(ang) * ln)],
             col + (255,), wd * s)
    circle(d, cx, cy, 13 * s, fill=(72, 92, 196, 255))


def obj_gato(im, cx, ground, t, s=1.0):
    inflate = .25 + .25 * (0.5 + 0.5 * math.sin(t * 2.6))
    sc = s * (1 + inflate * .30)
    contact_shadow(im, cx, ground + 16, 380 * sc)
    body_cy = ground - 168 * sc
    capsule(im, (cx + 150 * sc, body_cy + 60 * sc),
            (cx + 252 * sc, body_cy - 130 * sc - inflate * 60),
            (44 + inflate * 44) * sc, (250, 150, 84))
    d = ImageDraw.Draw(im, "RGBA")
    if inflate > .25:  # pelaje erizado
        for i in range(26):
            a = i / 26 * math.pi * 2
            x0 = cx + math.cos(a) * 168 * sc
            y0 = body_cy + math.sin(a) * 138 * sc
            x1 = cx + math.cos(a) * (168 + inflate * 64) * sc
            y1 = body_cy + math.sin(a) * (138 + inflate * 56) * sc
            line(d, [(x0, y0), (x1, y1)], (250, 150, 84, 255), 15 * sc)
    paste_blob(im, cx, body_cy, 360 * sc, 300 * sc, (252, 166, 96),
               light=.40, dark=.26)
    paste_blob(im, cx, body_cy + 52 * sc, 220 * sc, 190 * sc,
               (255, 226, 190), light=.44, dark=.16)
    for sgn in (-1, 1):
        paste_blob(im, cx + sgn * 108 * sc, ground - 26 * sc, 104 * sc,
                   58 * sc, (252, 166, 96), light=.42, dark=.24)
    hy = body_cy - 196 * sc
    d = ImageDraw.Draw(im, "RGBA")
    for sgn in (-1, 1):
        d.polygon([(cx + sgn * 118 * sc, hy - 66 * sc),
                   (cx + sgn * 168 * sc, hy - 196 * sc),
                   (cx + sgn * 44 * sc, hy - 128 * sc)],
                  fill=(250, 150, 84, 255))
        d.polygon([(cx + sgn * 112 * sc, hy - 92 * sc),
                   (cx + sgn * 142 * sc, hy - 168 * sc),
                   (cx + sgn * 66 * sc, hy - 122 * sc)],
                  fill=(255, 170, 190, 255))
    paste_blob(im, cx, hy, 330 * sc, 286 * sc, (252, 176, 108),
               light=.42, dark=.24)
    d = ImageDraw.Draw(im, "RGBA")
    for dx in (-52, 0, 52):
        line(d, [(cx + dx * sc, hy - 128 * sc), (cx + dx * sc, hy - 92 * sc)],
             (226, 118, 62, 255), 13 * sc)
    for sgn in (-1, 1):
        ex = cx + sgn * 66 * sc
        if inflate > .42:
            paste_blob(im, ex, hy - 6 * sc, 62 * sc, 74 * sc,
                       (255, 255, 255), light=.3, dark=.16)
            paste_blob(im, ex, hy, 26 * sc, 34 * sc, (40, 30, 40),
                       light=.3, dark=.2)
            d = ImageDraw.Draw(im, "RGBA")
            circle(d, ex - 6 * sc, hy - 10 * sc, 5 * sc,
                   fill=(255, 255, 255, 255))
        else:
            d.arc([ex - 26 * sc, hy - 24 * sc, ex + 26 * sc, hy + 22 * sc],
                  14, 166, fill=(90, 52, 40, 255),
                  width=max(4, int(10 * sc)))
        soft_ellipse(im, [cx + sgn * 104 * sc - 36 * sc, hy + 34 * sc,
                          cx + sgn * 104 * sc + 36 * sc, hy + 76 * sc],
                     BLUSH + (100,), 12)
        d = ImageDraw.Draw(im, "RGBA")
        for i in range(3):
            yy = hy + (30 + i * 22) * sc
            line(d, [(cx + sgn * 84 * sc, yy),
                     (cx + sgn * 196 * sc, yy - 14 * sc + i * 16 * sc)],
                 (255, 255, 255, 220), 6 * sc)
    paste_blob(im, cx, hy + 34 * sc, 34 * sc, 26 * sc, (244, 110, 140),
               light=.48, dark=.2)
    d = ImageDraw.Draw(im, "RGBA")
    if inflate > .42:
        paste_blob(im, cx, hy + 84 * sc, 52 * sc, 62 * sc, (146, 58, 58),
                   light=.2, dark=.32)
        paste_blob(im, cx, hy + 102 * sc, 32 * sc, 26 * sc, (248, 130, 140),
                   light=.36, dark=.16)
    else:
        d.arc([cx - 30 * sc, hy + 36 * sc, cx + 30 * sc, hy + 84 * sc],
              16, 164, fill=(150, 80, 60, 255), width=max(4, int(9 * sc)))


def obj_pulpo(im, cx, cy, t, s=1.0):
    cy += math.sin(t * 2.4) * 12
    for i in range(8):
        bx = cx + (i - 3.5) * 62 * s
        wave = math.sin(t * 5 + i * 1.3) * 26 * s
        capsule(im, (bx, cy + 120 * s), (bx + wave, cy + 250 * s),
                46 * s, (196, 110, 220))
        capsule(im, (bx + wave, cy + 250 * s), (bx - wave * .6, cy + 330 * s),
                36 * s, (176, 88, 204))
        for j in range(3):
            paste_blob(im, bx + wave * (j / 3), cy + (180 + j * 62) * s,
                       20 * s, 20 * s, (255, 190, 230), light=.5, dark=.16)
    paste_blob(im, cx, cy, 430 * s, 400 * s, (214, 128, 232),
               light=.42, dark=.28)
    paste_blob(im, cx - 90 * s, cy - 110 * s, 150 * s, 84 * s,
               (240, 190, 250), light=.55, dark=.1)
    d = ImageDraw.Draw(im, "RGBA")
    for sgn in (-1, 1):
        ex = cx + sgn * 84 * s
        paste_blob(im, ex, cy + 6 * s, 92 * s, 104 * s, (255, 255, 255),
                   light=.3, dark=.16)
        paste_blob(im, ex, cy + 14 * s, 46 * s, 58 * s, (44, 30, 60),
                   light=.3, dark=.2)
        d = ImageDraw.Draw(im, "RGBA")
        circle(d, ex - 12 * s, cy - 8 * s, 9 * s, fill=(255, 255, 255, 255))
        soft_ellipse(im, [cx + sgn * 150 * s - 42 * s, cy + 52 * s,
                          cx + sgn * 150 * s + 42 * s, cy + 100 * s],
                     BLUSH + (110,), 12)
    d = ImageDraw.Draw(im, "RGBA")
    d.arc([cx - 44 * s, cy + 44 * s, cx + 44 * s, cy + 116 * s], 16, 164,
          fill=(120, 50, 130, 255), width=max(5, int(11 * s)))
    pulse = .5 + .5 * math.sin(t * 7)  # corazones latiendo
    obj_corazon(im, cx - 196 * s, cy + 128 * s, t, .55 * s)
    obj_corazon(im, cx + 196 * s, cy + 128 * s, t + .5, .55 * s)
    obj_corazon(im, cx, cy + 122 * s, t, .62 * s)
    rng = random.Random(11)  # burbujas subiendo
    d = ImageDraw.Draw(im, "RGBA")
    for i in range(12):
        bx = cx + rng.uniform(-300, 300) * s
        by = cy + 300 * s - ((t * 60 + i * 97) % 560) * s
        r = rng.uniform(9, 22) * s
        d.ellipse([bx - r, by - r, bx + r, by + r],
                  outline=(200, 240, 255, 200), width=4)


def obj_telefono(im, cx, cy, t, s=1.0):
    x, y = cx - 84 * s, cy - 146 * s + math.sin(t * 3) * 9
    soft_ellipse(im, [x - 8, y + 238 * s, x + 168 * s, y + 292 * s],
                 (40, 14, 90, 110), 14)
    paste_blob(im, x + 84 * s, y + 146 * s, 168 * s, 292 * s, (52, 44, 110),
               light=.34, dark=.34)
    d = ImageDraw.Draw(im, "RGBA")
    rr(d, [x + 18 * s, y + 36 * s, x + 150 * s, y + 238 * s], 22 * s,
       fill=(120, 220, 240, 255))
    rr(d, [x + 18 * s, y + 36 * s, x + 150 * s, y + 118 * s], 22 * s,
       fill=(170, 240, 250, 160))
    paste_blob(im, x + 84 * s, y + 118 * s, 78 * s, 72 * s, SKIN,
               light=.38, dark=.24)
    paste_blob(im, x + 84 * s, y + 90 * s, 84 * s, 42 * s, HAIR,
               light=.34, dark=.30)
    paste_blob(im, x + 84 * s, y + 178 * s, 96 * s, 76 * s, HOOD,
               light=.38, dark=.26)
    d = ImageDraw.Draw(im, "RGBA")
    circle(d, x + 68 * s, y + 120 * s, 5 * s, fill=(50, 34, 40, 255))
    circle(d, x + 100 * s, y + 120 * s, 5 * s, fill=(50, 34, 40, 255))
    d.arc([x + 66 * s, y + 122 * s, x + 102 * s, y + 152 * s], 16, 164,
          fill=(168, 84, 66, 255), width=max(3, int(6 * s)))
    ax = x + 186 * s + math.sin(t * 6) * 13  # avión de papel: enviar
    d.polygon([(ax, y + 30 * s), (ax + 92 * s, y + 68 * s),
               (ax, y + 106 * s), (ax + 24 * s, y + 68 * s)],
              fill=(110, 255, 196, 255))
    d.polygon([(ax + 8 * s, y + 42 * s), (ax + 66 * s, y + 68 * s),
               (ax + 8 * s, y + 68 * s)], fill=(190, 255, 226, 200))


def obj_lupa(im, cx, cy, t, s=1.0):
    cx += math.sin(t * 2.2) * 14
    cy += math.cos(t * 2.8) * 10
    r = 118 * s
    capsule(im, (cx + r * .68, cy + r * .68), (cx + r * 1.45, cy + r * 1.45),
            44 * s, (150, 92, 60))
    soft_ellipse(im, [cx - r, cy - r, cx + r, cy + r], (170, 230, 255, 70), 18)
    d = ImageDraw.Draw(im, "RGBA")
    circle(d, cx, cy, r, outline=(255, 206, 74, 255),
           width=max(6, int(26 * s)))
    # ojo mirando dentro de la lupa (busca y no encuentra polvo)
    look = math.sin(t * 3.4) * 16 * s
    paste_blob(im, cx, cy, 150 * s, 104 * s, (255, 255, 255),
               light=.34, dark=.18)
    paste_blob(im, cx + look, cy, 72 * s, 72 * s, (96, 58, 36),
               light=.3, dark=.3)
    paste_blob(im, cx + look, cy, 40 * s, 40 * s, (26, 18, 22),
               light=.18, dark=.2)
    d = ImageDraw.Draw(im, "RGBA")
    circle(d, cx + look - 12 * s, cy - 14 * s, 9 * s,
           fill=(255, 255, 255, 255))
    for i in range(3):  # pestañas
        a = math.radians(215 + i * 55)
        line(d, [(cx + math.cos(a) * 72 * s, cy + math.sin(a) * 50 * s),
                 (cx + math.cos(a) * 96 * s, cy + math.sin(a) * 72 * s)],
             (88, 56, 44, 255), 9 * s)
    # brillo del cristal
    d.arc([cx - r * .78, cy - r * .78, cx + r * .78, cy + r * .78], 150, 235,
          fill=(255, 255, 255, 200), width=max(4, int(13 * s)))
    for i in range(5):
        a = i * 1.26 + t * 2
        paste_blob(im, cx + math.cos(a) * r * 1.3, cy + math.sin(a) * r * 1.3,
                   15 * s, 15 * s, (255, 240, 170), light=.55, dark=.1)


def obj_interrogacion(im, cx, cy, t, s=1.0):
    d = ImageDraw.Draw(im, "RGBA")
    f = font(230 * s)
    tw = d.textlength("?", font=f)
    yy = cy - 150 * s + math.sin(t * 3.2) * 14
    soft_ellipse(im, [cx - 90 * s, yy + 210 * s, cx + 90 * s, yy + 260 * s],
                 (40, 14, 90, 110), 14)
    d = ImageDraw.Draw(im, "RGBA")
    d.text((cx - tw / 2, yy), "?", font=f, fill=(255, 228, 110, 255),
           stroke_width=max(4, int(10 * s)), stroke_fill=(52, 28, 110, 255))
    for i, (qx, qy, qs) in enumerate([(-150, -60, 84), (140, -110, 66),
                                      (-130, 90, 58)]):
        f2 = font(qs * s)
        d.text((cx + qx * s, cy + qy * s + math.sin(t * 4 + i * 2) * 13),
               "?", font=f2, fill=(255, 190, 220, 255),
               stroke_width=6, stroke_fill=(52, 28, 110, 255))


FAMILIA = [
    dict(hood=(72, 92, 196), hood_d=(54, 70, 164), pants=(64, 76, 120),
         pants_d=(50, 60, 100), emblem=False, cap=(255, 150, 64)),
    dict(hood=(255, 138, 190), hood_d=(226, 100, 158), pants=(150, 92, 224),
         pants_d=(122, 70, 196), emblem=False, cap=None),
]


def obj_familia(im, t, expr, pose):
    char(im, 152, 1072, t + .4, expr=expr, pose=pose, scale=.68, **FAMILIA[0])
    char(im, 568, 1072, t + .8, expr=expr, pose=pose, scale=.68, **FAMILIA[1])
    char(im, 360, 1096, t, expr=expr, pose=pose, scale=.76)


# ------------------------------------------------- palabra clave y subtítulos
_badge_cache = {}


def _badge_strip(text, scale):
    key = (text, round(scale, 2))
    strip = _badge_cache.get(key)
    if strip is not None:
        return strip
    strip = Image.new("RGBA", (W, 150), (0, 0, 0, 0))
    d = ImageDraw.Draw(strip, "RGBA")
    size = 56
    while size > 28:
        f = font(size * scale)
        tw = d.textlength(text, font=f)
        if tw + 76 <= W - 40:
            break
        size -= 4
    x, y = (W - tw) / 2, 34
    soft_ellipse(strip, [x - 42, y + 44, x + tw + 42, y + 96 * scale],
                 (40, 14, 90, 110), 14)
    d = ImageDraw.Draw(strip, "RGBA")
    rr(d, [x - 38, y - 18, x + tw + 38, y + 82 * scale], 34,
       fill=(255, 214, 90, 255))
    rr(d, [x - 38, y - 18, x + tw + 38, y + 20], 34,
       fill=shade((255, 214, 90), .28) + (140,))
    d.text((x, y), text, font=f, fill=INK + (255,))
    if len(_badge_cache) > 48:
        _badge_cache.clear()
    _badge_cache[key] = strip
    return strip


def badge(im, text, t, duration):
    """Palabra clave grande con entrada elástica, bajo los subtítulos."""
    if not text or t < 0.25:
        return
    k = elastic(seg(t, 0.25, 0.75)) * (1 - seg(t, duration - .3, duration))
    if k <= 0:
        return
    scale = .62 + .38 * min(1.12, k)
    im.alpha_composite(_badge_strip(text, scale), (0, 128))
    for i in range(10):
        ang = i * 2.4 + t * 2
        paste_blob(im, 360 + math.cos(ang) * (240 + (i % 4) * 26),
                   196 + math.sin(ang) * 62, 16, 16, (150, 255, 205),
                   light=.52, dark=.16)


def word_times(text, duration):
    """Tiempos por palabra según su peso (largo + 2) en la escena."""
    words = text.split()
    if not words:
        return []
    weights = [len(w) + 2 for w in words]
    total = sum(weights)
    out, t = [], 0.0
    util = max(0.5, duration - 0.15)
    for w, wt in zip(words, weights):
        d = util * wt / total
        out.append((t, t + d, w))
        t += d
    return out


_sub_cache = {}


def _sub_strip(group_words, active):
    key = (group_words, active)
    strip = _sub_cache.get(key)
    if strip is not None:
        return strip
    strip = Image.new("RGBA", (W, 130), (0, 0, 0, 0))
    d = ImageDraw.Draw(strip, "RGBA")
    size = 47
    while size > 30:
        f = font(size)
        widths = [d.textlength(w, font=f) for w in group_words]
        if sum(widths) + 20 * (len(group_words) - 1) <= W - 64:
            break
        size -= 3
    total = sum(widths) + 20 * (len(group_words) - 1)
    x, y = (W - total) / 2, 24
    soft_ellipse(strip, [x - 36, y - 18, x + total + 36, y + 76],
                 (46, 20, 104, 105), 16)
    d = ImageDraw.Draw(strip, "RGBA")
    for i, (w, wd) in enumerate(zip(group_words, widths)):
        if i == active:
            rr(d, [x - 11, y - 7, x + wd + 11, y + 64], 18,
               fill=(255, 214, 90, 255))
            rr(d, [x - 11, y - 7, x + wd + 11, y + 24], 18,
               fill=(255, 238, 170, 150))
            d.text((x, y), w, font=f, fill=INK + (255,))
        else:
            d.text((x, y), w, font=f, fill=(255, 255, 255, 255),
                   stroke_width=8, stroke_fill=(52, 28, 110, 255))
        x += wd + 20
    if len(_sub_cache) > 96:
        _sub_cache.clear()
    _sub_cache[key] = strip
    return strip


def subtitles(im, t, words):
    """Arriba, grupos de 4 palabras, la activa resaltada en amarillo."""
    if not words:
        return
    idx = None
    for i, (a, b, _w) in enumerate(words):
        if a <= t < b:
            idx = i
            break
    if idx is None:
        idx = len(words) - 1 if t >= words[-1][1] else 0
    group = words[(idx // 4) * 4:(idx // 4) * 4 + 4]
    strip = _sub_strip(tuple(w for _a, _b, w in group), idx % 4)
    im.alpha_composite(strip, (0, 34))


# ------------------------------------------------------------------- escena
# Objetos que flotan a la derecha de la mascota; el resto manda en la escena.
_FLOTANTES = {
    "sol": obj_sol, "cerebro": obj_cerebro, "corazon": obj_corazon,
    "reloj": obj_reloj, "telefono": obj_telefono, "lupa": obj_lupa,
    "interrogacion": obj_interrogacion,
}


def frame(scene, t, duration, words=None):
    """Un cuadro 720x1280 (RGBA) de la escena en el segundo t."""
    s = normalizar(scene)
    im = background(t, s["fondo"])
    entrada = elastic(seg(t, 0, 0.55))       # entrada elástica
    caida = (1 - min(1.0, entrada)) * 170    # cae rebotando al entrar
    objeto, expr, pose = s["objeto"], s["expresion"], s["pose"]
    ground = 1072 + caida
    if objeto == "puerta":
        obj_puerta(im, 468, 1120, t, ease(seg(t, 0.15, 1.35)))
        char(im, 262, ground, t, expr=expr, pose=pose, scale=1.0, look=12)
    elif objeto == "familia":
        obj_familia(im, t, expr, pose)
    elif objeto == "gato":
        char(im, 212, ground, t, expr=expr, pose=pose, scale=1.0, look=14)
        obj_gato(im, 524, 1088 + caida * .5, t, s=.66)
    elif objeto == "pulpo":
        char(im, 208, ground, t, expr=expr, pose=pose, scale=1.0, look=14)
        obj_pulpo(im, 500, 500 + caida * .5, t, s=.70)
    elif objeto in _FLOTANTES:
        char(im, 256, ground, t, expr=expr, pose=pose, scale=1.0, look=12)
        flot = math.sin(t * 2.4) * 13
        escala = .92 * (0.55 + 0.45 * min(1.1, entrada))
        escala *= {"telefono": 1.28, "cerebro": 1.18, "corazon": 1.22}.get(objeto, 1.0)
        _FLOTANTES[objeto](im, 548, 452 + flot - caida * .4, t, s=escala)
    else:  # ninguno: la mascota manda, más grande
        char(im, 360, ground, t, expr=expr, pose=pose, scale=1.0)
    badge(im, s["palabra_clave"], t, duration)
    subtitles(im, t, words if words is not None
              else word_times(s["narracion"], duration))
    return im


def render_scene(scene, duration, audio, out, fps=FPS):
    """Produce el MP4 de una escena 2D (720x1280) con su audio.

    Los cuadros se pasan por pipe a FFmpeg; codificación ligera
    (libx264 ultrafast, 1 hilo, crf 20, aac) para instancias pequeñas.
    """
    s = normalizar(scene)
    words = word_times(s["narracion"], duration)
    total = max(1, int(round(duration * fps)))
    cmd = ["ffmpeg", "-v", "error", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
           "-r", str(fps), "-i", "-", "-i", str(audio),
           "-map", "0:v", "-map", "1:a", "-vf", "setsar=1", "-af", "apad",
           "-t", str(duration), "-r", str(fps),
           "-c:v", "libx264", "-preset", "ultrafast", "-threads", "1",
           "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-ar", "48000", "-ac", "2", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stderr=subprocess.PIPE)
    try:
        for i in range(total):
            proc.stdin.write(frame(s, i / fps, duration, words).tobytes())
        proc.stdin.close()
    except (BrokenPipeError, OSError):
        pass
    err = proc.stderr.read().decode("utf-8", "replace")
    if proc.wait() != 0:
        raise RuntimeError(f"FFmpeg falló en la escena 2D:\n{err[-1200:]}")
    return out
